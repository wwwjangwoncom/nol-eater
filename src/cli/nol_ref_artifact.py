"""Canonical NOL @R binary graph artifact encoder/decoder (stdlib only)."""

from hashlib import sha256
import re

MAGIC = b"NOLG\x01"
GRAPH_SCHEMA = "nol.ref-graph.v1"
_STRING_RE = re.compile(r"(?:[A-Za-z][A-Za-z0-9_]{0,63}|[a-z][a-z0-9_]*(?:[.][a-z][a-z0-9_]*)+)")
FLAG_PROOF = 0x01
FLAG_WIRE_RUN = 0x02
FLAG_PATTERN = 0x04
MAGIC_V2 = b"NOLG\x02"
_ALIAS_RE = re.compile(r"([A-Za-z][A-Za-z0-9_]*?)(0|[1-9][0-9]*)")
MAX_ARTIFACT_BYTES = 262144
MAX_SOURCE_BYTES = 262144
MAX_STRINGS = 8192
MAX_RECORDS = 4096
MAX_STRING_BYTES = 256
MAX_VARINT = 0xFFFFFFFF

TYPES = ("object", "array", "string", "number", "bool", "sha256", "epoch_ms")
TYPE_TO_ID = {t: i for i, t in enumerate(TYPES)}
REF_INPUT, REF_PORT = 0, 1
GUARD_NONE, GUARD_POS, GUARD_NEG = 0, 1, 2
_GRAPH_KEYS = {"schema", "name", "inputs", "nodes", "wires", "outputs", "contract_sha256", "graph_sha256"}


def _sha256_bytes(value, label):
    if not isinstance(value, str) or len(value) != 64:
        raise ValueError(f"invalid {label}")
    try:
        raw = bytes.fromhex(value)
    except ValueError as exc:
        raise ValueError(f"invalid {label}") from exc
    if raw.hex() != value:
        raise ValueError(f"noncanonical {label}")
    return raw


def _check_str(value, label):
    if not isinstance(value, str) or len(value)>MAX_STRING_BYTES or not _STRING_RE.fullmatch(value):
        raise ValueError(f"invalid {label}")
    raw = value.encode("utf-8")
    if len(raw) > MAX_STRING_BYTES:
        raise ValueError(f"{label} exceeds {MAX_STRING_BYTES} bytes")
    return raw


def _split_port_ref(ref, label):
    if not isinstance(ref, str) or "." not in ref:
        raise ValueError(f"invalid {label}")
    alias, port = ref.split(".", 1)
    if not alias or not port or "." in port:
        raise ValueError(f"invalid {label}")
    return alias, port


def _parse_source_ref(ref, label):
    if not isinstance(ref, str) or not ref:
        raise ValueError(f"invalid {label}")
    if ref.startswith("$"):
        name = ref[1:]
        if not name:
            raise ValueError(f"invalid {label}")
        return (REF_INPUT, name)
    alias, port = _split_port_ref(ref, label)
    return (REF_PORT, alias, port)


def _parse_guard(guard):
    if guard is None:
        return (GUARD_NONE, None)
    if not isinstance(guard, str) or not guard:
        raise ValueError("invalid guard")
    if guard.startswith("!"):
        return (GUARD_NEG, _parse_source_ref(guard[1:], "guard"))
    return (GUARD_POS, _parse_source_ref(guard, "guard"))


def _enc_varint(n):
    if type(n) is not int or n < 0 or n > MAX_VARINT:
        raise ValueError("varint out of range")
    out = bytearray()
    while n >= 0x80:
        out.append((n & 0x7F) | 0x80)
        n >>= 7
    out.append(n)
    return bytes(out)


class _Reader:
    def __init__(self, buf):
        self.buf = buf
        self.pos = 0

    def take(self, n):
        if n < 0 or self.pos + n > len(self.buf):
            raise ValueError("truncated artifact")
        data = self.buf[self.pos : self.pos + n]
        self.pos += n
        return data

    def u8(self):
        return self.take(1)[0]

    def varint(self):
        val = shift = 0
        while True:
            b = self.u8()
            if shift == 28 and b > 0x0F:
                raise ValueError("varint overflow")
            if shift > 28:
                raise ValueError("varint overflow")
            val |= (b & 0x7F) << shift
            if not (b & 0x80):
                if shift > 0 and b == 0:
                    raise ValueError("noncanonical varint")
                return val
            shift += 7

    def idx(self, limit, label):
        i = self.varint()
        if i >= limit:
            raise ValueError(f"unknown {label} index")
        return i


def _validate_graph(graph, catalog, compile_source, format_graph, direct_validator=None):
    if not isinstance(graph, dict) or set(graph.keys()) != _GRAPH_KEYS:
        raise ValueError("invalid graph schema")
    if not all(type(graph[k]) is dict for k in ("inputs","nodes","outputs")) or type(graph["wires"]) is not list:
        raise ValueError("invalid graph record maps")
    if sum(len(graph[k]) for k in ("inputs","nodes","wires","outputs"))>MAX_RECORDS:
        raise ValueError("graph records exceed bound")
    if direct_validator is not None:
        if direct_validator(graph,catalog)!=graph:raise ValueError("graph fails direct canonical validation")
        return None
    formatted = format_graph(graph)
    if not isinstance(formatted, str) or len(formatted.encode("utf-8")) > MAX_SOURCE_BYTES:
        raise ValueError("formatted source invalid or exceeds bound")
    try:
        recompiled = compile_source(formatted, catalog)
    except Exception as exc:
        raise ValueError(f"compile failed: {exc}") from exc
    if recompiled != graph:
        raise ValueError("graph does not match recompiled canonical form")
    return formatted


def _collect_strings(graph):
    s = {graph["name"]}
    for name, typ in graph["inputs"].items():
        if typ not in TYPE_TO_ID:
            raise ValueError(f"unknown type: {typ}")
        s.add(name)
    for alias, node in graph["nodes"].items():
        if not isinstance(node, dict) or "node_id" not in node:
            raise ValueError("invalid node entry")
        s.add(alias)
        s.add(node["node_id"])
    for wire in graph["wires"]:
        ref = _parse_source_ref(wire["source"], "wire source")
        s.update(ref[1:])
        s.update(_split_port_ref(wire["to"], "wire target"))
        gtag, gref = _parse_guard(wire.get("guard"))
        if gtag != GUARD_NONE:
            s.update(gref[1:])
    for out_name, out_ref in graph["outputs"].items():
        s.add(out_name)
        s.update(_split_port_ref(out_ref, "output ref"))
    encoded = sorted((_check_str(x, "string"), x) for x in s)
    if len(encoded) > MAX_STRINGS:
        raise ValueError("string table exceeds bound")
    table = [raw for raw, _ in encoded]
    index = {text: i for i, (_, text) in enumerate(encoded)}
    return table, index


def _enc_ref(ref, idx):
    if ref[0] == REF_INPUT:
        return bytes((REF_INPUT,)) + _enc_varint(idx[ref[1]])
    return bytes((REF_PORT,)) + _enc_varint(idx[ref[1]]) + _enc_varint(idx[ref[2]])


def _dec_ref(r, strings):
    tag = r.u8()
    if tag == REF_INPUT:
        return "$" + strings[r.idx(len(strings), "input")]
    if tag == REF_PORT:
        alias = strings[r.idx(len(strings), "alias")]
        port = strings[r.idx(len(strings), "port")]
        return f"{alias}.{port}"
    raise ValueError("unknown source ref tag")


def _enc_guard(guard,idx):
    tag,ref=_parse_guard(guard)
    return bytes((tag,))+(_enc_ref(ref,idx) if tag!=GUARD_NONE else b"")

def _dec_guard(r,strings):
    tag=r.u8()
    if tag==GUARD_NONE:return None
    if tag==GUARD_POS:return _dec_ref(r,strings)
    if tag==GUARD_NEG:return "!"+_dec_ref(r,strings)
    raise ValueError("unknown guard tag")

def _enc_wires_raw(wires,idx):
    out=bytearray(_enc_varint(len(wires)))
    for w in wires:
        out.extend(_enc_ref(_parse_source_ref(w["source"],"wire source"),idx))
        alias,port=_split_port_ref(w["to"],"wire target")
        out.extend(_enc_varint(idx[alias]));out.extend(_enc_varint(idx[port]))
        out.extend(_enc_guard(w["guard"],idx))
    return bytes(out)

def _enc_wires_runs(wires,node_aliases,idx):
    alias_ord={name:i for i,name in enumerate(node_aliases)}
    out=bytearray(_enc_varint(len(wires)));i=0
    while i<len(wires):
        w=wires[i];src=w["source"];guard=w["guard"]
        alias,port=_split_port_ref(w["to"],"wire target");start=alias_ord[alias]
        count=1
        while i+count<len(wires):
            other=wires[i+count]
            na,np=_split_port_ref(other["to"],"wire target")
            if other["source"]!=src or other["guard"]!=guard or np!=port or alias_ord[na]!=start+count:break
            count+=1
        out.append(1 if count>=2 else 0)
        if count>=2:out.extend(_enc_varint(count))
        out.extend(_enc_ref(_parse_source_ref(src,"wire source"),idx));out.extend(_enc_varint(start))
        out.extend(_enc_varint(idx[port]));out.extend(_enc_guard(guard,idx));i+=count
    return bytes(out)

def _dec_wires_runs(r,node_aliases,strings,total):
    wires=[]
    while len(wires)<total:
        tag=r.u8()
        if tag==0:count=1
        elif tag==1:
            count=r.varint()
            if count<2:raise ValueError("invalid wire run length")
        else:raise ValueError("unknown wire run tag")
        if count>total-len(wires):raise ValueError("wire run exceeds declared total")
        source=_dec_ref(r,strings);start=r.idx(len(node_aliases),"target alias")
        if count>len(node_aliases)-start:raise ValueError("wire run exceeds alias bounds")
        port=strings[r.idx(len(strings),"target port")];guard=_dec_guard(r,strings)
        wires.extend({"source":source,"to":node_aliases[start+k]+"."+port,"guard":guard} for k in range(count))
    return wires

def _catalog_entry(catalog, node_id):
    if not isinstance(catalog, dict) or node_id not in catalog:
        raise ValueError(f"missing catalog node: {node_id}")
    entry = catalog[node_id]
    if not isinstance(entry, dict) or entry.get("effect")!="pure_det" or "version" not in entry or "source_sha256" not in entry:
        raise ValueError(f"invalid catalog entry: {node_id}")
    if type(entry["version"]) is not str or not 1<=len(entry["version"])<=64:raise ValueError("invalid catalog version")
    _sha256_bytes(entry["source_sha256"],"catalog source SHA")
    return {"node_id": node_id, "version": entry["version"], "source_sha256": entry["source_sha256"]}


def _enc_str(value,label):
    raw=_check_str(value,label);return _enc_varint(len(raw))+raw

def _dec_str(r,label):
    n=r.varint()
    if not 1<=n<=MAX_STRING_BYTES:raise ValueError("invalid pattern string length")
    text=r.take(n).decode("ascii");_check_str(text,label);return text

def _match_alias_range(aliases):
    if not 2<=len(aliases)<=MAX_RECORDS:return None
    prefix=None;parsed=[]
    for alias in aliases:
        m=_ALIAS_RE.fullmatch(alias)
        if not m or len(alias)>64:return None
        p,d=m.group(1),int(m.group(2))
        if m.group(2)!=str(d):return None
        if prefix is None:prefix=p
        elif prefix!=p:return None
        parsed.append(d)
    parsed.sort();start=parsed[0];count=len(parsed)
    if start+count-1>MAX_VARINT or any(d!=start+i for i,d in enumerate(parsed)):return None
    return prefix,start,count

def _enc_pattern_ref(ref,input_idx,alias_off):
    parsed=_parse_source_ref(ref,"pattern ref")
    if parsed[0]==REF_INPUT:return bytes((REF_INPUT,))+_enc_varint(input_idx[parsed[1]])
    return bytes((REF_PORT,))+_enc_varint(alias_off[parsed[1]])+_enc_str(parsed[2],"port")

def _dec_pattern_ref(r,inputs,aliases):
    tag=r.u8()
    if tag==REF_INPUT:return "$"+inputs[r.idx(len(inputs),"pattern input")]
    if tag==REF_PORT:return aliases[r.idx(len(aliases),"pattern alias")]+"."+_dec_str(r,"port")
    raise ValueError("unknown pattern reference")

def _enc_pattern_body(graph):
    nodes=graph["nodes"];pattern=_match_alias_range(list(nodes))
    if pattern is None:return None
    prefix,start,count=pattern
    aliases=[prefix+str(start+i) for i in range(count)]
    if set(aliases)!=set(nodes):return None
    alias_off={alias:i for i,alias in enumerate(aliases)}
    pin=nodes[aliases[0]]
    if any(nodes[alias]!=pin for alias in aliases):return None
    inputs=graph["inputs"];names=sorted(inputs);input_idx={k:i for i,k in enumerate(names)}
    groups={}
    for w in graph["wires"]:
        alias,port=_split_port_ref(w["to"],"pattern target")
        key=(w["source"],port,w["guard"]);seen=groups.setdefault(key,set())
        if alias in seen:return None
        seen.add(alias)
    if any(len(group)!=count for group in groups.values()):return None
    if len(inputs)+count+count*len(groups)+len(graph["outputs"])>MAX_RECORDS:return None
    buf=bytearray(_enc_str(graph["name"],"graph name")+_enc_varint(len(names)))
    for name in names:buf.extend(_enc_str(name,"input")+bytes((TYPE_TO_ID[inputs[name]],)))
    buf.extend(_enc_str(prefix,"alias prefix")+_enc_varint(start)+_enc_varint(count)+_enc_str(pin["node_id"],"node ID"))
    buf.extend(_enc_varint(len(groups)))
    for src,port,guard in sorted(groups,key=lambda k:(k[0],k[1],k[2] or "")):
        buf.extend(_enc_pattern_ref(src,input_idx,alias_off)+_enc_str(port,"target port"))
        if guard is None:buf.append(GUARD_NONE)
        else:
            neg=guard.startswith("!");buf.append(GUARD_NEG if neg else GUARD_POS)
            buf.extend(_enc_pattern_ref(guard[1:] if neg else guard,input_idx,alias_off))
    buf.extend(_enc_varint(len(graph["outputs"])))
    for name,ref in sorted(graph["outputs"].items()):
        alias,port=_split_port_ref(ref,"pattern output")
        buf.extend(_enc_str(name,"output")+_enc_varint(alias_off[alias])+_enc_str(port,"output port"))
    return bytes(buf)

def _dec_pattern_body(r,catalog):
    name=_dec_str(r,"graph name");n_in=r.varint()
    if n_in>MAX_RECORDS:raise ValueError("pattern input count exceeds bound")
    inputs={};in_names=[]
    for _ in range(n_in):
        key=_dec_str(r,"input");tid=r.u8()
        if key in inputs or tid>=len(TYPES):raise ValueError("duplicate or invalid pattern input")
        inputs[key]=TYPES[tid];in_names.append(key)
    prefix=_dec_str(r,"alias prefix");start=r.varint();count=r.varint()
    if not 2<=count<=MAX_RECORDS-n_in or start+count-1>MAX_VARINT or len(prefix)+len(str(start+count-1))>64:
        raise ValueError("pattern alias expansion exceeds bound")
    aliases=[prefix+str(start+i) for i in range(count)]
    if _match_alias_range(aliases)!=(prefix,start,count):raise ValueError("noncanonical alias pattern")
    pin=_catalog_entry(catalog,_dec_str(r,"node ID"));nodes={alias:dict(pin) for alias in aliases}
    n_groups=r.varint()
    if n_in+count+count*n_groups>MAX_RECORDS:raise ValueError("pattern wire expansion exceeds bound")
    seen=set();wires=[]
    for _ in range(n_groups):
        src=_dec_pattern_ref(r,in_names,aliases);port=_dec_str(r,"target port");tag=r.u8()
        if tag==GUARD_NONE:guard=None
        elif tag in (GUARD_POS,GUARD_NEG):
            raw=_dec_pattern_ref(r,in_names,aliases);guard=("!" if tag==GUARD_NEG else "")+raw
        else:raise ValueError("invalid pattern guard")
        group=(src,port,guard)
        if group in seen:raise ValueError("duplicate pattern wire group")
        seen.add(group)
        wires.extend({"source":src,"to":alias+"."+port,"guard":guard} for alias in aliases)
    n_out=r.varint()
    if n_in+count+len(wires)+n_out>MAX_RECORDS:raise ValueError("pattern output expansion exceeds bound")
    outputs={}
    for _ in range(n_out):
        key=_dec_str(r,"output")
        if key in outputs:raise ValueError("duplicate pattern output")
        outputs[key]=aliases[r.idx(count,"output alias")]+"."+_dec_str(r,"output port")
    wires.sort(key=lambda w:(w["to"],w["guard"] or "",w["source"]))
    return {"name":name,"inputs":inputs,"nodes":nodes,"wires":wires,"outputs":outputs}


def pack_graph(graph, catalog, compile_source, format_graph, proof_sha=None, artifact_version=2, *, direct_validator=None):
    """Validate and encode a canonical NOL @R graph into a NOLG v1 artifact."""
    if type(artifact_version) is not int or artifact_version not in (1,2):raise ValueError("unsupported artifact version")
    _validate_graph(graph, catalog, compile_source, format_graph, direct_validator)
    if len(graph["inputs"]) + len(graph["nodes"]) + len(graph["wires"]) + len(graph["outputs"]) > MAX_RECORDS:
        raise ValueError("graph records exceed bound")

    flags = FLAG_PROOF if proof_sha is not None else 0
    proof_raw = _sha256_bytes(proof_sha, "proof_sha") if proof_sha is not None else b""
    graph_raw = _sha256_bytes(graph["graph_sha256"], "graph_sha256")
    contract_raw = _sha256_bytes(graph["contract_sha256"], "contract_sha256")

    table, idx = _collect_strings(graph)
    raw_wires=_enc_wires_raw(graph["wires"],idx)
    run_wires=_enc_wires_runs(graph["wires"],sorted(graph["nodes"]),idx)
    if len(run_wires)<len(raw_wires):flags|=FLAG_WIRE_RUN;wire_bytes=run_wires
    else:wire_bytes=raw_wires
    magic=MAGIC if artifact_version==1 else MAGIC_V2
    out = bytearray(magic)
    out.append(flags)
    out.extend(graph_raw)
    out.extend(contract_raw)
    out.extend(proof_raw)

    out.extend(_enc_varint(len(table)))
    for raw in table:
        out.extend(_enc_varint(len(raw)))
        out.extend(raw)

    out.extend(_enc_varint(idx[graph["name"]]))

    inputs = sorted(graph["inputs"].items())
    out.extend(_enc_varint(len(inputs)))
    for name, typ in inputs:
        out.extend(_enc_varint(idx[name]))
        out.append(TYPE_TO_ID[typ])

    nodes = sorted(graph["nodes"].items())
    out.extend(_enc_varint(len(nodes)))
    for alias, node in nodes:
        _catalog_entry(catalog, node["node_id"])
        out.extend(_enc_varint(idx[alias]))
        out.extend(_enc_varint(idx[node["node_id"]]))

    out.extend(wire_bytes)

    outputs = sorted(graph["outputs"].items())
    out.extend(_enc_varint(len(outputs)))
    for name, ref in outputs:
        alias, port = _split_port_ref(ref, "output ref")
        out.extend(_enc_varint(idx[name]))
        out.extend(_enc_varint(idx[alias]))
        out.extend(_enc_varint(idx[port]))

    payload = bytes(out)
    artifact = payload + sha256(payload).digest()
    if artifact_version==2:
        body=_enc_pattern_body(graph)
        if body is not None:
            pattern=magic+bytes((FLAG_PATTERN|(FLAG_PROOF if proof_sha is not None else 0),))+graph_raw+contract_raw+proof_raw+body
            encoded=pattern+sha256(pattern).digest()
            if len(encoded)<len(artifact):artifact=encoded
    if len(artifact) > MAX_ARTIFACT_BYTES:
        raise ValueError("artifact exceeds bound")
    return artifact


def _dec_regular_body(r,catalog,flags):
    str_count = r.varint()
    if str_count == 0 or str_count > MAX_STRINGS:
        raise ValueError("invalid string table length")
    strings, prev_raw = [], None
    for _ in range(str_count):
        slen = r.varint()
        if slen == 0 or slen > MAX_STRING_BYTES:
            raise ValueError("invalid string length")
        sraw = r.take(slen)
        if prev_raw is not None and sraw <= prev_raw:
            raise ValueError("duplicate or noncanonical string table")
        try:
            text=sraw.decode("utf-8");_check_str(text,"artifact string");strings.append(text)
        except UnicodeDecodeError as exc:
            raise ValueError("invalid UTF-8 string") from exc
        prev_raw = sraw

    name = strings[r.idx(str_count, "graph name")]
    total_records = 0

    def _count(n):
        nonlocal total_records
        total_records += n
        if total_records > MAX_RECORDS:
            raise ValueError("graph records exceed bound")
        return n

    inputs = {}
    for _ in range(_count(r.varint())):
        iname = strings[r.idx(str_count, "input")]
        if iname in inputs:
            raise ValueError("duplicate input")
        tid = r.u8()
        if tid >= len(TYPES):
            raise ValueError("unknown type")
        inputs[iname] = TYPES[tid]

    nodes = {}
    for _ in range(_count(r.varint())):
        alias = strings[r.idx(str_count, "alias")]
        if alias in nodes:
            raise ValueError("duplicate node alias")
        node_id = strings[r.idx(str_count, "node_id")]
        nodes[alias] = _catalog_entry(catalog, node_id)

    total_wires=_count(r.varint())
    if flags&FLAG_WIRE_RUN:
        wires=_dec_wires_runs(r,list(nodes),strings,total_wires)
    else:
        wires=[]
        for _ in range(total_wires):
            source=_dec_ref(r,strings)
            to_alias=strings[r.idx(str_count,"target alias")];to_port=strings[r.idx(str_count,"target port")]
            guard=_dec_guard(r,strings)
            wires.append({"source":source,"to":f"{to_alias}.{to_port}","guard":guard})

    outputs = {}
    for _ in range(_count(r.varint())):
        oname = strings[r.idx(str_count, "output")]
        if oname in outputs:
            raise ValueError("duplicate output")
        alias = strings[r.idx(str_count, "output alias")]
        port = strings[r.idx(str_count, "output port")]
        outputs[oname] = f"{alias}.{port}"

    return {"name":name,"inputs":inputs,"nodes":nodes,"wires":wires,"outputs":outputs}

def unpack_graph(data, catalog, compile_source, format_graph, *, direct_validator=None):
    """Decode, verify, recompile, and check canonical repack equality for a NOLG v1 artifact."""
    if not isinstance(data, (bytes, bytearray)):
        raise ValueError("artifact must be bytes")
    if len(data) > MAX_ARTIFACT_BYTES or len(data) < len(MAGIC) + 1 + 64 + 32:
        raise ValueError("invalid artifact length")
    raw = bytes(data)
    payload, checksum = raw[:-32], raw[-32:]
    if sha256(payload).digest() != checksum:
        raise ValueError("checksum mismatch")

    r = _Reader(payload)
    magic=r.take(len(MAGIC))
    if magic not in (MAGIC,MAGIC_V2):raise ValueError("invalid magic or version")
    version=magic[-1];flags=r.u8()
    allowed=FLAG_PROOF|FLAG_WIRE_RUN|(FLAG_PATTERN if version==2 else 0)
    if flags&~allowed or (flags&FLAG_PATTERN and flags&FLAG_WIRE_RUN):raise ValueError("unknown or ambiguous flags")
    graph_sha = r.take(32).hex()
    contract_sha = r.take(32).hex()
    proof_sha = r.take(32).hex() if (flags & FLAG_PROOF) else None

    body=_dec_pattern_body(r,catalog) if flags&FLAG_PATTERN else _dec_regular_body(r,catalog,flags)
    if r.pos != len(payload):
        raise ValueError("trailing bytes in artifact")

    reconstructed={"schema":GRAPH_SCHEMA,**body,"contract_sha256":contract_sha,"graph_sha256":graph_sha}
    if direct_validator is not None:
        compiled = direct_validator(reconstructed,catalog)
    else:
        formatted = format_graph(reconstructed)
        if not isinstance(formatted, str) or len(formatted.encode("utf-8")) > MAX_SOURCE_BYTES:
            raise ValueError("formatted source invalid or exceeds bound")
        try:
            compiled = compile_source(formatted, catalog)
        except Exception as exc:
            raise ValueError(f"compile failed: {exc}") from exc
    if compiled!=reconstructed or compiled.get("graph_sha256") != graph_sha or compiled.get("contract_sha256") != contract_sha:
        raise ValueError("graph or contract SHA256 mismatch")

    repacked = pack_graph(compiled, catalog, compile_source, format_graph, proof_sha=proof_sha,artifact_version=version,direct_validator=direct_validator)
    if repacked != raw:
        raise ValueError("noncanonical artifact encoding")

    return {
        "graph": compiled,
        "formatted_source": None if direct_validator is not None else format_graph(compiled),
        "proof_certificate_sha256": proof_sha,
        "proof_verified":False,"artifact_version":version,
        "artifact_sha256": sha256(raw).hexdigest(),
    }
