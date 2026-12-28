"""Opt-in stdlib Notion transport. The deterministic room node stays offline."""
import argparse
from contextlib import closing
from pathlib import Path
import hmac
import json
import os
import re
import sqlite3
import sys
import time
import uuid
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

try:
    from . import notion_chat_room as room
except ImportError:  # standalone entry point
    import notion_chat_room as room


VERSION = "2026-12-01"
ORIGIN = "https://api.notion.com/v1"
SCHEMA = {"Message":"title", "Speaker":"select", "Type":"select", "Status":"select",
          "Timestamp":"date", "Detail":"rich_text", "Link":"url", "Dedup":"rich_text"}
READ_SCHEMA = {k:v for k,v in SCHEMA.items() if k != "Dedup"}
ALIASES = {"Message":("Message","메시지"), "Speaker":("Speaker","화자"),
           "Type":("Type","유형"), "Status":("Status","상태"),
           "Timestamp":("Timestamp","시각"), "Detail":("Detail","상세"),
           "Link":("Link","링크"), "Dedup":("Dedup",), "Assignee":("Assignee",)}
PREFLIGHT_NODE = "notion.connection_preflight.v1"

MAX_BYTES = 16 * 1024 * 1024
MAX_INPUT = 2 * 1024 * 1024
HASH = re.compile(r"[0-9a-f]{64}")
UUID = re.compile(r"[0-9a-fA-F]{32}|[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")


class TransportError(Exception):
    pass


class RowDataError(TransportError):
    """A known, in-scope page has incomplete content; never a query/scope error."""
    def __init__(self, page_id, field, reason):
        super().__init__(f"Malformed Notion row {page_id}: {field} {reason}")
        self.diagnostic={"page_id":page_id,"field":field,"reason":reason}


def require(ok, reason):
    if not ok:
        raise TransportError(reason)


def identifier(value):
    require(isinstance(value, str) and UUID.fullmatch(value), "Expected a Notion UUID")
    return str(uuid.UUID(value))


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class HTTPS:
    def __init__(self, token):
        require(isinstance(token, str) and re.fullmatch(r"[A-Za-z0-9_\-.]{1,512}", token),
                "Missing or invalid secure Notion token environment")
        self._headers = {"Authorization": "Bearer " + token, "Notion-Version": VERSION,
                         "Content-Type": "application/json"}
        self._opener = build_opener(ProxyHandler({}), NoRedirect())
        self._next_request = 0.0

    def __call__(self, method, path, body):
        remaining = self._next_request - time.monotonic()
        if remaining > 0:
            time.sleep(remaining)
        self._next_request = time.monotonic() + 0.35
        request = Request(ORIGIN + path, method=method, headers=self._headers,
                          data=None if body is None else json.dumps(body).encode())
        try:
            with self._opener.open(request, timeout=12) as reply:
                data = reply.read(MAX_BYTES + 1)
        except HTTPError as e:
            with e:
                # Never log provider bodies, request headers or exception detail.
                return e.code, e.headers.get("Retry-After"), None
        except (URLError, OSError):
            raise TransportError("Notion network unavailable") from None
        require(len(data) <= MAX_BYTES, "Notion response exceeded size limit")
        try:
            return 200, None, json.loads(data)
        except (ValueError, UnicodeError):
            raise TransportError("Invalid Notion JSON") from None


class Adapter:
    def __init__(self, source, allowlist, transport, sleeper=time.sleep):
        self.source = identifier(source)
        require(self.source in {identifier(x) for x in allowlist}, "Notion data source not allowlisted")
        self.prefix = "/data_sources/" + self.source
        self.transport = transport
        self.sleep = sleeper

    def call(self, method, path, body=None, read_only=True):
        for attempt in range(4 if read_only else 1):
            code, retry_after, data = self.transport(method, path, body)
            if 200 <= code < 300:
                require(isinstance(data, dict), "Invalid Notion object")
                return data
            if code == 429 and read_only and attempt < 3:
                delay = int(retry_after) if isinstance(retry_after, str) and re.fullmatch(r"[0-9]{1,3}", retry_after) else 1
                require(delay <= 30, "Notion Retry-After exceeds 30 seconds")
                self.sleep(max(1, delay))
                continue
            raise TransportError(f"Notion HTTP {code}")
        raise TransportError("Notion rate limit retries exhausted")

    def schema(self, *, require_dedup=False):
        data = self.call("GET", self.prefix)
        return resolve_schema(data,self.source,require_dedup=require_dedup)

    def query(self, props, filters=None):
        names = ["Dedup"] if filters is not None else [*READ_SCHEMA, *({"Assignee"} & props.keys())]
        path = self.prefix + "/query?" + urlencode([("filter_properties", props[n]["name"]) for n in names])
        body = {"page_size": 100, "sorts": [{"timestamp": "created_time", "direction": "ascending"}]}
        if filters is not None:
            body["filter"] = filters
        pages = []
        cursors = set()
        ids = set()
        for _ in range(200):
            data = self.call("POST", path, body)
            require(data.get("object") == "list" and type(data.get("has_more")) is bool,
                    "Invalid Notion pagination shape")
            state = data.get("request_status")
            require(state is None or isinstance(state, dict) and state.get("type") == "complete" and not state.get("incomplete_reason"),
                    "Notion query reported incomplete results")
            data_pages = data.get("results")
            require(isinstance(data_pages, list) and len(data_pages) <= 100, "Invalid Notion result page")
            for page in data_pages:
                pid = self.check_page(page)
                require(pid not in ids, "Duplicate Notion page during pagination")
                ids.add(pid)
                pages.append(page)
            require(len(pages) <= 10000, "Notion room snapshot exceeded 10000 rows")
            cursor = data.get("next_cursor")
            if not data["has_more"]:
                require(cursor is None, "Inconsistent Notion next cursor")
                return pages
            require(isinstance(cursor, str) and 0 < len(cursor) <= 1024 and cursor not in cursors,
                    "Repeated or invalid Notion pagination cursor")
            cursors.add(cursor)
            body = {**body, "start_cursor": cursor}
        raise TransportError("Notion pagination budget exhausted")

    def check_page(self, page):
        require(isinstance(page, dict) and page.get("object") == "page", "Unexpected Notion result type")
        parent = page.get("parent")
        require(isinstance(parent, dict) and parent.get("type") == "data_source_id"
                and identifier(parent.get("data_source_id")) == self.source, "Notion page outside allowed source")
        require(page.get("archived", False) is False and page.get("is_archived", False) is False
                and page.get("in_trash", False) is False,
                "Archived or trashed Notion page")
        return identifier(page.get("id"))

    def post(self, proposed, approval, journal_path, props):
        fingerprint = proposed["dedup_sha256"]
        require(isinstance(approval, str) and HASH.fullmatch(approval) and hmac.compare_digest(approval, fingerprint),
                "Explicit approval for the exact post hash is required")
        require(isinstance(journal_path, (str, os.PathLike)) and bool(os.fspath(journal_path))
                and os.fspath(journal_path) != ":memory:", "Durable writer journal required")
        canonical_payload = proposed["payload"]
        for k,v in canonical_payload["properties"].items():
            require(k in props,"Room schema mismatch: missing approved property")
            if "select" in v:
                require(k in props, "Missing required select field")
                options = props[k]["definition"].get("select", {}).get("options", [])
                require(any(isinstance(o,dict) and o.get("name") == v["select"]["name"] for o in options),
                        "Selected value is not preconfigured in destination schema")
        payload = {**canonical_payload,"properties":{props[k]["name"]:v for k,v in canonical_payload["properties"].items()}}
        filt = {"property":props["Dedup"]["name"],"rich_text":{"equals":fingerprint}}
        # Resolve remote identity before opening a local DB transaction. A durable
        # claim then serializes concurrent same-journal writers. No automatic retry.
        existing = self.query(props,filt)
        require(len(existing)<=1, "Multiple remote rows share the dedup hash")
        if existing:
            p = existing[0]
            require(rich_value(p["properties"]["Dedup"]["rich_text"]) == fingerprint, "Remote dedup field mismatch")
            pid = self.check_page(p)
        with closing(sqlite3.connect(journal_path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS writes (source TEXT, hash TEXT, page TEXT, PRIMARY KEY(source, hash))")
            if existing:
                db.execute("INSERT OR REPLACE INTO writes VALUES (?,?,?)", (self.source,fingerprint,pid))
                return {"op":"post","state":"duplicate","page_id":pid,"dedup_sha256":fingerprint,"create_attempted":False}
            claim = db.execute("INSERT OR IGNORE INTO writes VALUES (?,?,NULL)", (self.source,fingerprint))
            require(claim.rowcount == 1, "Prior post claim unresolved; reconcile in Notion; do not retry")
        try:
            p = self.call("POST","/pages",payload,read_only=False)
            pid = self.check_page(p)
            verified = self.query(props,filt)
            require(len(verified) == 1 and self.check_page(verified[0]) == pid
                    and rich_value(verified[0]["properties"]["Dedup"]["rich_text"]) == fingerprint,
                    "Created page could not be independently verified")
        except (TransportError, KeyError, TypeError, ValueError):
            raise TransportError("Post outcome not verified; keep journal and reconcile in Notion") from None
        with closing(sqlite3.connect(journal_path)) as db, db:
            db.execute("UPDATE writes SET page=? WHERE source=? AND hash=?", (pid,self.source,fingerprint))
        return {"op":"post","state":"created","page_id":pid,"dedup_sha256":fingerprint,"create_attempted":True}

    def run(self, request, *, approval=None, journal_path=None, quarantine_ledger=None, acknowledge=()):
        args = source_input(request,self.source)
        require(isinstance(acknowledge,(tuple,list)) and len(acknowledge)<=1000 and
                all(isinstance(x,str) and HASH.fullmatch(x) for x in acknowledge)
                and len(set(acknowledge))==len(acknowledge),"Invalid quarantine acknowledgements")
        require(not acknowledge or quarantine_ledger,"Quarantine acknowledgements require a local ledger")
        if args["op"] == "post":
            require(quarantine_ledger is None and not acknowledge,"No quarantine flags on post")
            proposed = room.run(room.NODE,args)
            if approval is None:
                return {"op":"post","state":"preview","dedup_sha256":proposed["dedup_sha256"],"payload":proposed["payload"]}
            require(isinstance(approval,str) and HASH.fullmatch(approval) and
                    hmac.compare_digest(approval,proposed["dedup_sha256"]), "Explicit approval for the exact post hash is required")
            return self.post(proposed,approval,journal_path,self.schema(require_dedup=True))
        require(approval is None and journal_path is None, "Write flags only allowed for post")
        props = self.schema()
        allowed = room.speakers(args["speakers"])
        return read_snapshot(args,self.query(props),allowed,props,self.source,quarantine_ledger,acknowledge)


def resolve_schema(data, source, *, require_dedup=False):
    """Only exact explicitly supported names with exact property types are mapped."""
    require(isinstance(data,dict) and data.get("object") == "data_source"
            and identifier(data.get("id")) == identifier(source), "Data source identity mismatch")
    raw = data.get("properties")
    require(isinstance(raw,dict),"Room schema mismatch")
    mapped = {}
    for k,t in {**SCHEMA,"Assignee":"select"}.items():
        found = [name for name in ALIASES[k] if name in raw]
        require(len(found)<=1, f"Room schema mismatch: ambiguous aliases for {k}")
        if not found:
            require(k not in READ_SCHEMA and (k != "Dedup" or not require_dedup),
                    f"Room schema mismatch: missing {k}" +
                    ("; posting requires a Dedup rich_text property" if k=="Dedup" else ""))
            continue
        definition = raw[found[0]]
        if k=="Dedup" and not require_dedup and (not isinstance(definition,dict) or definition.get("type") != t):
            continue  # not participating in any read or write
        require(isinstance(definition,dict) and definition.get("type")==t,
                f"Room schema mismatch: invalid type for {k}")
        mapped[k]={"name":found[0],"definition":definition}
    return mapped


def connection_preflight(source, allowlist, credentials_present, request):
    """Deterministic supplied-snapshot readiness check; not live authorization."""
    require(type(credentials_present) is bool,"Credentials presence must be a Boolean")
    source=identifier(source)
    allowed=source in {identifier(item) for item in allowlist}
    room.exact(request,{"op"},{"schema_snapshot","capabilities","speakers"})
    require(request["op"]=="preflight","Invalid preflight operation")
    caps=request.get("capabilities",{})
    room.exact(caps,set(),{"read","insert"})
    require(all(type(v) is bool or v is None for v in caps.values()),"Invalid capability declarations")
    reported={"read":caps.get("read"),"insert":caps.get("insert")}
    expected_speakers=room.speakers(request["speakers"]) if "speakers" in request else None
    mapping={}
    issues=[]
    snapshot=request.get("schema_snapshot")
    if not allowed: issues.append("source_not_allowlisted")
    if not credentials_present: issues.append("secure_credentials_missing")
    if snapshot is None:
        issues.append("schema_snapshot_missing")
    elif allowed:
        try:
            mapping=resolve_schema(snapshot,source)
        except TransportError as e:
            issues.append(str(e))
    option_checks={}
    expected={"Type":room.TYPES,"Status":room.STATUSES}
    if expected_speakers is not None: expected["Speaker"]=expected_speakers
    if mapping:
        for field,values in expected.items():
            settings=mapping[field]["definition"].get("select")
            options=settings.get("options",[]) if isinstance(settings,dict) else []
            actual={o["name"] for o in options if isinstance(o,dict) and isinstance(o.get("name"),str)} if isinstance(options,list) else set()
            option_checks[field]=set(values)<=actual
            if not option_checks[field]: issues.append("incomplete_declared_options_"+field)
    if "Dedup" not in mapping: issues.append("dedup_missing_or_wrong_type")
    if reported["read"] is not True: issues.append("read_capability_not_confirmed")
    if reported["insert"] is not True: issues.append("insert_capability_not_confirmed")
    if not allowed:
        next_action="authorize_exact_data_source_outside_node"
    elif not credentials_present:
        next_action="inject_connection_token_securely_outside_node"
    elif not mapping:
        next_action="verify_exact_scope_and_schema_snapshot"
    elif reported["read"] is not True:
        next_action="verify_declared_read_capability"
    elif "Dedup" not in mapping:
        next_action="read_only; operator_must_authorize_dedup_rich_text_property"
    elif reported["insert"] is not True:
        next_action="read_only; verify_insert_capability"
    else:
        next_action="explicitly_authorized_live_read_then_review_exact_post_hash"
    return room.seal({"node":PREFLIGHT_NODE,"op":"preflight","scope_allowlisted":allowed,
                "credentials_present":credentials_present,"schema_supplied":snapshot is not None,
                "schema_mapping":{k:v["name"] for k,v in mapping.items()},
                "declared_capabilities":reported,"option_coverage":option_checks,"live_permissions_verified":False,
                "read_schema_ready":bool(mapping),"post_schema_ready":"Dedup" in mapping,
                "issues":issues,"next_action":next_action,"external_actions":0,"extra_llm_calls":0,
                "advisory_only":True})


def rich_value(values):
    require(isinstance(values,list) and len(values)<=100, "Invalid Notion rich text")
    result=[]
    for v in values:
        require(isinstance(v,dict) and v.get("type") == "text" and isinstance(v.get("plain_text"),str),
                "Only plain text is allowed in Notion room")
        result.append(v["plain_text"])
    return "".join(result)


def unpack(page, allowed, props):
    """Normalize one verified in-scope page and return explicit fallback provenance."""
    pid = identifier(page.get("id"))
    p = page.get("properties")
    def check(ok,field,reason):
        if not ok: raise RowDataError(pid,field,reason)
    check(isinstance(p,dict),"properties","missing")
    def field(name, kind, inner=None, optional=False):
        prop = p.get(props[name]["name"])
        check(isinstance(prop,dict) and kind in prop,name,"missing")
        value = prop[kind]
        if optional and value is None:
            return None
        if inner:
            check(isinstance(value,dict) and isinstance(value.get(inner),str) and bool(value[inner].strip()),
                  name,"empty_or_invalid")
            return value[inner]
        return value
    def checked_stamp(value, name):
        try:
            return room.stamp(value)
        except (ValueError, TypeError, OverflowError):
            raise RowDataError(pid,name,"empty_or_invalid") from None
    def checked_rich(name,kind):
        try:
            return rich_value(field(name,kind))
        except RowDataError:
            raise
        except TransportError:
            raise RowDataError(pid,name,"invalid_plain_text") from None

    edited=checked_stamp(page.get("last_edited_time"),"last_edited_time")
    timestamp=field("Timestamp","date")
    fallback=None
    if timestamp is None:
        # Only the provider's genuinely blank date is eligible, never malformed
        # or missing property data. Creation time is authoritative and immutable.
        created=checked_stamp(page.get("created_time"),"created_time")
        check(created<=edited,"created_time","after_last_edited_time")
        ts=created
        fallback={"page_id":pid,"field":"Timestamp","provenance":"notion_created_time_fallback",
                  "explicit_timestamp":None,"fallback_timestamp":created}
    else:
        check(isinstance(timestamp,dict),"Timestamp","empty_or_invalid")
        ts=checked_stamp(timestamp.get("start"),"Timestamp")
    out = {"page_id":pid, "last_edited_time":edited,
           "speaker":field("Speaker","select","name"),
           "type":field("Type","select","name"),
           "status":field("Status","select","name"),
           "timestamp":ts,
           "message":checked_rich("Message","title"),
           "detail":checked_rich("Detail","rich_text"),
           "link":field("Link","url"),
           "assignee":field("Assignee","select","name",optional=True) if "Assignee" in props else None}
    try:
        return room.normalize(out,allowed),fallback
    except (ValueError, TypeError, KeyError, OverflowError):
        raise RowDataError(pid,"room_contract","invalid_required_value") from None


def quarantine_diagnostic(page, source, error, props):
    """Metadata and exact revision digest only; never expose raw invalid data."""
    row=dict(error.diagnostic)
    try:
        edited=room.stamp(page.get("last_edited_time"))
    except (ValueError,TypeError,OverflowError):
        edited=None
    fingerprint=None
    if edited is not None:
        fingerprint=room.digest({"source":source,"page_id":row["page_id"],"edited":edited,
                                  "field":row["field"],"reason":row["reason"],
                                  "created_time":page.get("created_time"),"properties":page.get("properties")})
    row.update(last_edited_time=edited,fingerprint=fingerprint,acknowledgeable=fingerprint is not None)
    if row["field"]=="Detail":
        properties=page.get("properties")
        prop=properties.get(props["Detail"]["name"]) if isinstance(properties,dict) else None
        pieces=prop.get("rich_text") if isinstance(prop,dict) else None
        if isinstance(pieces,list):
            kinds=[]
            for piece in pieces[:100]:
                if isinstance(piece,dict) and piece.get("type")=="mention":
                    value=piece.get("mention")
                    kind=value.get("type") if isinstance(value,dict) else None
                    kinds.append(kind if kind in ("user","page","database","date","link_preview","template_mention","custom_emoji") else "unrecognized")
            if kinds: row["display_only_mentions"]={"provenance":"notion_rich_text_mention_types","types":kinds}
    return row


def quarantine_records(path, source, invalid, acknowledge):
    """Only explicit operator flags can modify this source-bound local ledger."""
    if path is None: return {}
    require(isinstance(path,(str,os.PathLike)) and bool(os.fspath(path)) and os.fspath(path)!=":memory:",
            "A durable quarantine ledger is required")
    path=Path(path)
    require(not path.is_symlink() and (not path.exists() or path.is_file()),"Invalid quarantine ledger path")
    live={v["fingerprint"]:v for v in invalid if v["acknowledgeable"]}
    require(all(h in live for h in acknowledge),"Quarantine acknowledgement does not match this fresh snapshot")
    if not path.exists() and not acknowledge: return {}
    connector=sqlite3.connect(path) if acknowledge else sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)
    with closing(connector) as db, db:
        if acknowledge:
            db.execute("CREATE TABLE IF NOT EXISTS quarantine (source TEXT, page_id TEXT, edited TEXT, fingerprint TEXT, PRIMARY KEY(source,page_id,edited,fingerprint))")
            db.executemany("INSERT OR IGNORE INTO quarantine VALUES (?,?,?,?)",
                           [(source,live[h]["page_id"],live[h]["last_edited_time"],h) for h in acknowledge])
        rows=db.execute("SELECT page_id,edited,fingerprint FROM quarantine WHERE source=? LIMIT 10001",(source,)).fetchall()
        require(len(rows)<=10000,"Quarantine ledger exceeds history limit")
        result={}
        for pid,edited,fingerprint in rows:
            require(identifier(pid)==pid and room.stamp(edited)==edited and isinstance(fingerprint,str) and
                    HASH.fullmatch(fingerprint),"Malformed quarantine ledger")
            result.setdefault(pid,set()).add((edited,fingerprint))
        return result


def recover_changes(result, valid, history, args):
    """Recover valid repaired revisions even when behind another row's cursor."""
    if args["op"]!="poll": return []
    conflicts=[]
    changes={c["row"]["page_id"]:c for c in result["changes"]}
    for row in valid:
        pid=row["page_id"]
        if pid not in history: continue
        last=max(time for time,_ in history[pid])
        current=row["last_edited_time"]
        already=args.get("seen",{}).get(pid)
        if already is not None: already=room.stamp(already)
        if current<=last or (already is not None and already>current):
            conflicts.append({"page_id":pid,"last_edited_time":current,
                              "last_acknowledged_time":last,"reason":"ambiguous_repaired_revision"})
            continue
        if already==current: continue
        candidate=changes.get(pid)
        if candidate is None:
            candidate={"kind":"edited","row":row}
            changes[pid]=candidate
        candidate["quarantine_recovered"]=True
        result["seen"][pid]=current
    result["changes"]=sorted(changes.values(),key=lambda change:room.key(change["row"]))
    result["count"]=len(changes)
    result["should_fire"]=bool(changes)
    result["quiet"]=not changes
    return conflicts


def read_snapshot(args, pages, allowed, props, source, ledger=None, acknowledge=()):
    valid=[];invalid=[];fallbacks=[]
    for page in pages:
        try:
            row, fallback=unpack(page,allowed,props)
            valid.append(row)
            if fallback is not None: fallbacks.append(fallback)
        except RowDataError as exc:
            invalid.append(quarantine_diagnostic(page,source,exc,props))
    history=quarantine_records(ledger,source,invalid,acknowledge)
    for row in invalid:
        row["acknowledged"]=(row["last_edited_time"],row["fingerprint"]) in history.get(row["page_id"],set())
    result=room.run(room.NODE,{**args,"rows":valid})
    if not invalid and not fallbacks and not history: return result
    result.pop("result_sha256")
    conflicts=recover_changes(result,valid,history,args)
    fallback_ids={v["page_id"] for v in fallbacks}
    if args["op"]=="status":
        for row in result["pending_instructions"]:
            if row["page_id"] in fallback_ids:
                row["timestamp_provenance"]="notion_created_time_fallback"
    else:
        for change in result["changes"]:
            if change["row"]["page_id"] in fallback_ids:
                change["row"]["timestamp_provenance"]="notion_created_time_fallback"
    unknown=[row for row in invalid if not row["acknowledged"]]
    complete=not invalid and not conflicts
    ready=not unknown and not conflicts
    result.update(snapshot_complete=complete, queried_row_count=len(pages),
                  valid_row_count=len(valid), invalid_row_count=len(invalid),
                  acknowledged_quarantine_count=len(invalid)-len(unknown),
                  unacknowledged_quarantine_count=len(unknown),
                  invalid_rows=sorted(invalid,key=lambda x:x["page_id"]),
                  timestamp_fallbacks=sorted(fallbacks,key=lambda x:x["page_id"]),
                  quarantine_recovery_conflicts=sorted(conflicts,key=lambda x:x["page_id"]))
    if not complete:
        result.update(automation_safe=ready,monitor_ready=ready)
        if args["op"]=="poll":
            result["quiet"]=False
            result["checkpoint_safe"]=ready
            if not ready:
                result.update(advisory_observed_changes=result["changes"],
                            advisory_observed_count=result["count"],
                            changes=[],count=0,cursor=args["cursor"],seen=args.get("seen",{}),
                            should_fire=False)
        else:
            result["counts_partial"]=True
    elif args["op"]=="poll":
        result.update(checkpoint_safe=True,monitor_ready=True)
    return room.seal(result)


def source_input(request, source):
    require(isinstance(request,dict), "Invalid room operation")
    fields = {"poll":({"op","speakers","cursor"},{"seen"}), "status":({"op","speakers"},{"recent_limit"}),
              "post":({"op","speakers","entry"},set())}
    require(isinstance(request.get("op"),str) and request["op"] in fields, "Invalid room operation")
    required, optional = fields[request["op"]]
    room.exact(request,required,optional)
    room.speakers(request["speakers"])
    if request["op"] == "post":
        return {**request,"data_source_id":source,"seen_hashes":[]}
    room.run(room.NODE,{**request,"rows":[]})  # validate before network
    return request


def main():
    if hasattr(sys.stdout,"reconfigure"): sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr,"reconfigure"): sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source",required=True)
    parser.add_argument("--approve-sha256",help="Explicitly approve the exact preview hash; never put this in input JSON")
    parser.add_argument("--journal",help="Private durable SQLite filename shared by all local writers")
    parser.add_argument("--quarantine-ledger",help="Private local SQLite ledger for exact row acknowledgements")
    parser.add_argument("--ack-quarantine-sha256",action="append",default=[],help="Locally acknowledge exact current quarantine fingerprint; no external write")
    ns = parser.parse_args()
    try:
        raw=sys.stdin.buffer.read(MAX_INPUT+1)
        require(len(raw)<=MAX_INPUT,"Input exceeded 2 MiB")
        request=json.loads(raw)
        source=identifier(ns.source)
        allow=os.environ.get("NOL_NOTION_ALLOWED_SOURCES","").split(",")
        if isinstance(request,dict) and request.get("op")=="preflight":
            require(ns.approve_sha256 is None and ns.journal is None and ns.quarantine_ledger is None and not ns.ack_quarantine_sha256,"No write flags on preflight")
            # Only the fact of a secure token being supplied enters the pure node.
            result=connection_preflight(source,allow if allow!=[""] else [],
                                        bool(os.environ.get("NOL_NOTION_TOKEN")),request)
        else:
            preview=isinstance(request,dict) and request.get("op")=="post" and ns.approve_sha256 is None
            transport=None if preview else HTTPS(os.environ.get("NOL_NOTION_TOKEN"))
            result=Adapter(source,allow,transport).run(request,approval=ns.approve_sha256,journal_path=ns.journal,
                                                       quarantine_ledger=ns.quarantine_ledger, acknowledge=ns.ack_quarantine_sha256)
        print(json.dumps(result,ensure_ascii=False))
        if result.get("snapshot_complete") is False: return 4 if result.get("monitor_ready") else 3
        return 1 if result.get("quiet") else 0
    except TransportError as e:
        print(str(e),file=sys.stderr)
    except (ValueError,TypeError,KeyError,AttributeError,sqlite3.Error,OSError):
        print("Invalid room data, unavailable local journal, or transport setup error",file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
