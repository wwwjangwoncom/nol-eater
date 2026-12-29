// SPDX-License-Identifier: MIT
//
// Minimal persistent numeric NOL geometry daemon (Rust std-only).
//
// Intentionally bounded subset: accepts only pure, gate-free, single-chain
// numeric graphs with a single final answer node and no caching/state/trace.
// All unsupported programs or instructions are rejected with a JSON error so
// the host JS bridge can fall back to its public JS reference implementation.

use std::collections::{HashMap, HashSet};
use std::io::{self, Read, Write};

const MAX_FRAME_BYTES: usize = 16 * 1024 * 1024;
const MAX_DEPTH: usize = 48;
const MAX_GRAPH_ID_LEN: usize = 64;
const MAX_GRAPHS: usize = 256;
const MAX_NODES: usize = 128;
const MAX_DECODE_VALUES: usize = 300_000;
const MAX_OPCODES_PER_NODE: usize = 4096;
const MAX_TOTAL_OPCODES: usize = 16384;
const MAX_STACK: usize = 256;

const TAG_NULL: u8 = 0;
const TAG_FALSE: u8 = 1;
const TAG_TRUE: u8 = 2;
const TAG_F64: u8 = 3;
const TAG_STR: u8 = 4;
const TAG_ARR: u8 = 5;
const TAG_OBJ: u8 = 6;

enum Value {
    Null,
    Bool(bool),
    Num(f64),
    Str(String),
    Arr(Vec<Value>),
    Obj(HashMap<String, Value>),
}

#[derive(Clone, Copy, PartialEq)]
enum BinOp {
    Add,
    Sub,
    Mul,
    Div,
    Rem,
}

#[derive(Clone, Copy, PartialEq)]
enum Op {
    Const(f64),
    LoadInput,
    Neg,
    Bin(BinOp),
    Return,
}

#[derive(PartialEq)]
struct CompiledGraph {
    nodes: Vec<Vec<Op>>,
}

struct Decoder<'a> {
    buf: &'a [u8],
    pos: usize,
    remaining_values: usize,
}

impl<'a> Decoder<'a> {
    fn new(buf: &'a [u8]) -> Self {
        Self { buf, pos: 0, remaining_values: MAX_DECODE_VALUES }
    }

    fn take(&mut self, n: usize) -> Result<&'a [u8], &'static str> {
        let end = self
            .pos
            .checked_add(n)
            .ok_or("unsupported: wire overflow")?;
        let slice = self
            .buf
            .get(self.pos..end)
            .ok_or("unsupported: truncated wire payload")?;
        self.pos = end;
        Ok(slice)
    }

    fn read_u8(&mut self) -> Result<u8, &'static str> {
        Ok(self.take(1)?[0])
    }

    fn read_u32_le(&mut self) -> Result<usize, &'static str> {
        let b = self.take(4)?;
        Ok(u32::from_le_bytes([b[0], b[1], b[2], b[3]]) as usize)
    }

    fn read_f64_le(&mut self) -> Result<f64, &'static str> {
        let b = self.take(8)?;
        Ok(f64::from_le_bytes([
            b[0], b[1], b[2], b[3], b[4], b[5], b[6], b[7],
        ]))
    }

    fn read_str(&mut self) -> Result<String, &'static str> {
        let len = self.read_u32_le()?;
        let bytes = self.take(len)?;
        let s = std::str::from_utf8(bytes).map_err(|_| "unsupported: invalid utf8")?;
        Ok(s.to_owned())
    }

    fn decode_value(&mut self, depth: usize) -> Result<Value, &'static str> {
        self.remaining_values = self.remaining_values.checked_sub(1).ok_or("unsupported: wire value budget exceeded")?;
        if depth > MAX_DEPTH {
            return Err("unsupported: nesting depth exceeded");
        }
        match self.read_u8()? {
            TAG_NULL => Ok(Value::Null),
            TAG_FALSE => Ok(Value::Bool(false)),
            TAG_TRUE => Ok(Value::Bool(true)),
            TAG_F64 => Ok(Value::Num(self.read_f64_le()?)),
            TAG_STR => Ok(Value::Str(self.read_str()?)),
            TAG_ARR => {
                let count = self.read_u32_le()?;
                let rem = self.buf.len().saturating_sub(self.pos);
                if count > rem || count > self.remaining_values {
                    return Err("unsupported: truncated array");
                }
                let mut out = Vec::with_capacity(count);
                for _ in 0..count {
                    out.push(self.decode_value(depth + 1)?);
                }
                Ok(Value::Arr(out))
            }
            TAG_OBJ => {
                let count = self.read_u32_le()?;
                let rem = self.buf.len().saturating_sub(self.pos);
                // Minimum 5 bytes per pair: 1-byte key tag + 4-byte key len (+ value).
                if count > rem / 5 || count > self.remaining_values {
                    return Err("unsupported: truncated object");
                }
                let mut map = HashMap::with_capacity(count);
                for _ in 0..count {
                    if self.read_u8()? != TAG_STR {
                        return Err("unsupported: non-string object key");
                    }
                    let key = self.read_str()?;
                    let val = self.decode_value(depth + 1)?;
                    if map.insert(key, val).is_some() {
                        return Err("unsupported: duplicate object key");
                    }
                }
                Ok(Value::Obj(map))
            }
            _ => Err("unsupported: unknown wire tag"),
        }
    }

    fn decode_root(&mut self) -> Result<Value, &'static str> {
        let val = self.decode_value(0)?;
        if self.pos != self.buf.len() {
            return Err("unsupported: trailing bytes");
        }
        Ok(val)
    }
}

#[inline]
fn norm_zero(x: f64) -> f64 {
    if x == 0.0 {
        0.0
    } else {
        x
    }
}

fn is_valid_graph_id(id: &str) -> bool {
    !id.is_empty() && id.len() <= MAX_GRAPH_ID_LEN && id.bytes().all(|b| b.is_ascii_hexdigit())
}

fn get_obj<'a>(
    map: &'a HashMap<String, Value>,
    key: &str,
) -> Result<&'a HashMap<String, Value>, &'static str> {
    match map.get(key) {
        Some(Value::Obj(o)) => Ok(o),
        _ => Err("unsupported: expected object field"),
    }
}

fn get_arr<'a>(
    map: &'a HashMap<String, Value>,
    key: &str,
) -> Result<&'a Vec<Value>, &'static str> {
    match map.get(key) {
        Some(Value::Arr(a)) => Ok(a),
        _ => Err("unsupported: expected array field"),
    }
}

fn get_str<'a>(map: &'a HashMap<String, Value>, key: &str) -> Result<&'a str, &'static str> {
    match map.get(key) {
        Some(Value::Str(s)) => Ok(s.as_str()),
        _ => Err("unsupported: expected string field"),
    }
}

fn get_finite_f64(map: &HashMap<String, Value>, key: &str) -> Result<f64, &'static str> {
    match map.get(key) {
        Some(Value::Num(n)) if n.is_finite() => Ok(norm_zero(*n)),
        _ => Err("unsupported: expected finite number"),
    }
}

fn require_empty_obj_if_present(
    map: &HashMap<String, Value>,
    key: &str,
) -> Result<(), &'static str> {
    match map.get(key) {
        None => Ok(()),
        Some(Value::Obj(o)) if o.is_empty() => Ok(()),
        _ => Err("unsupported: non-empty map field"),
    }
}

fn require_empty_arr_if_present(
    map: &HashMap<String, Value>,
    key: &str,
) -> Result<(), &'static str> {
    match map.get(key) {
        None => Ok(()),
        Some(Value::Arr(a)) if a.is_empty() => Ok(()),
        _ => Err("unsupported: non-empty array field"),
    }
}

fn compile_main(main: &[Value], total_ops: &mut usize) -> Result<Vec<Op>, &'static str> {
    if main.is_empty() || main.len() > MAX_OPCODES_PER_NODE {
        return Err("unsupported: invalid opcode count");
    }
    *total_ops = total_ops
        .checked_add(main.len())
        .ok_or("unsupported: opcode budget exceeded")?;
    if *total_ops > MAX_TOTAL_OPCODES {
        return Err("unsupported: opcode budget exceeded");
    }

    let mut ops = Vec::with_capacity(main.len());
    let mut stack_depth: usize = 0;

    for (idx, item) in main.iter().enumerate() {
        let instr = match item {
            Value::Arr(a) => a,
            _ => return Err("unsupported: malformed instruction"),
        };
        // Public compiler emits [opcode, operand, optional_operand, source_line].
        if instr.len() != 4 || !matches!(instr[2], Value::Null) || !matches!(instr[3], Value::Num(n) if n.is_finite()) {
            return Err("unsupported: invalid bytecode framing");
        }
        let opcode = match instr.first() {
            Some(Value::Str(s)) => s.as_str(),
            _ => return Err("unsupported: invalid opcode"),
        };

        let is_last = idx + 1 == main.len();
        match opcode {
            "CONST" => {
                if is_last {
                    return Err("unsupported: invalid CONST");
                }
                let n = match &instr[1] {
                    Value::Num(n) if n.is_finite() => norm_zero(*n),
                    _ => return Err("unsupported: non-finite CONST"),
                };
                if stack_depth >= MAX_STACK {
                    return Err("unsupported: stack limit exceeded");
                }
                stack_depth += 1;
                ops.push(Op::Const(n));
            }
            "LOAD" => {
                if is_last {
                    return Err("unsupported: invalid LOAD");
                }
                match &instr[1] {
                    Value::Str(s) if s == "input" => {}
                    _ => return Err("unsupported: invalid LOAD target"),
                }
                if stack_depth >= MAX_STACK {
                    return Err("unsupported: stack limit exceeded");
                }
                stack_depth += 1;
                ops.push(Op::LoadInput);
            }
            "UNARY" => {
                if is_last || stack_depth < 1 {
                    return Err("unsupported: invalid UNARY");
                }
                match &instr[1] {
                    Value::Str(s) if s == "-" => {}
                    _ => return Err("unsupported: invalid UNARY op"),
                }
                ops.push(Op::Neg);
            }
            "BIN" => {
                if is_last || stack_depth < 2 {
                    return Err("unsupported: invalid BIN");
                }
                let bin = match &instr[1] {
                    Value::Str(s) => match s.as_str() {
                        "+" => BinOp::Add,
                        "-" => BinOp::Sub,
                        "*" => BinOp::Mul,
                        "/" => BinOp::Div,
                        "%" => BinOp::Rem,
                        _ => return Err("unsupported: invalid BIN op"),
                    },
                    _ => return Err("unsupported: invalid BIN op"),
                };
                stack_depth -= 1;
                ops.push(Op::Bin(bin));
            }
            "RETURN" => {
                if !matches!(instr[1], Value::Null) || !is_last || stack_depth != 1 {
                    return Err("unsupported: invalid RETURN");
                }
                ops.push(Op::Return);
            }
            _ => return Err("unsupported: unknown instruction"),
        }
    }

    if !matches!(ops.last(), Some(Op::Return)) {
        return Err("unsupported: missing RETURN");
    }
    Ok(ops)
}

fn compile_graph(graph: &HashMap<String, Value>) -> Result<CompiledGraph, &'static str> {
    if graph.keys().any(|k| !matches!(k.as_str(), "sig" | "pure" | "order" | "nodes" | "answerIds")) {
        return Err("unsupported: unexpected graph field");
    }
    match graph.get("pure") {
        Some(Value::Bool(true)) => {}
        _ => return Err("unsupported: graph must be pure"),
    }

    let order_vals = get_arr(graph, "order")?;
    if order_vals.is_empty() || order_vals.len() > MAX_NODES {
        return Err("unsupported: invalid node count");
    }

    let mut order = Vec::with_capacity(order_vals.len());
    let mut seen = HashSet::with_capacity(order_vals.len());
    for v in order_vals {
        let id = match v {
            Value::Str(s) if !s.is_empty() => s.as_str(),
            _ => return Err("unsupported: invalid order node id"),
        };
        if !seen.insert(id) {
            return Err("unsupported: duplicate node in order");
        }
        order.push(id);
    }

    let nodes_map = get_obj(graph, "nodes")?;
    if nodes_map.len() != order.len() {
        return Err("unsupported: nodes length mismatch");
    }

    let answer_ids = get_arr(graph, "answerIds")?;
    if answer_ids.len() != 1 {
        return Err("unsupported: must have single answerId");
    }
    match &answer_ids[0] {
        Value::Str(s) if s.as_str() == *order.last().ok_or("unsupported: empty order")? => {}
        _ => return Err("unsupported: answerId must match final node"),
    }

    let mut compiled_nodes = Vec::with_capacity(order.len());
    let mut total_ops = 0usize;

    for (i, &node_id) in order.iter().enumerate() {
        let node = get_obj(nodes_map, node_id)?;
        if node.keys().any(|k| !matches!(k.as_str(), "name" | "gate" | "storedInput" | "inputSpec" | "mods" | "rootId" | "statePrefix")) {
            return Err("unsupported: unexpected node field");
        }
        match node.get("gate") {
            Some(Value::Bool(false)) => {}
            _ => return Err("unsupported: gate nodes not allowed"),
        }

        let input_spec = get_obj(node, "inputSpec")?;
        if input_spec.keys().any(|k| !matches!(k.as_str(), "mode" | "from")) {
            return Err("unsupported: unexpected input spec");
        }
        let mode = get_str(input_spec, "mode")?;
        if i == 0 {
            if mode != "start" {
                return Err("unsupported: first node must start");
            }
            if let Some(v) = input_spec.get("from") {
                if !matches!(v, Value::Null) {
                    return Err("unsupported: start node cannot have from");
                }
            }
        } else {
            if mode != "single" {
                return Err("unsupported: chain requires single mode");
            }
            let from = get_str(input_spec, "from")?;
            if from != order[i - 1] {
                return Err("unsupported: non-contiguous chain");
            }
        }

        let root_id = get_str(node, "rootId")?;
        let mods = get_obj(node, "mods")?;
        if mods.len() != 1 {
            return Err("unsupported: expected single root mod");
        }
        let root_mod = get_obj(mods, root_id)?;
        if root_mod.keys().any(|k| !matches!(k.as_str(), "main" | "fn" | "use" | "then")) {
            return Err("unsupported: unexpected module field");
        }
        require_empty_obj_if_present(root_mod, "fn")?;
        require_empty_obj_if_present(root_mod, "use")?;
        require_empty_arr_if_present(root_mod, "then")?;

        let main = get_arr(root_mod, "main")?;
        let ops = compile_main(main, &mut total_ops)?;
        compiled_nodes.push(ops);
    }

    Ok(CompiledGraph {
        nodes: compiled_nodes,
    })
}

fn eval_graph(graph: &CompiledGraph, input: f64) -> Result<(f64, Vec<f64>), &'static str> {
    let mut current = norm_zero(input);
    if !current.is_finite() {
        return Err("unsupported: non-finite input");
    }

    let mut stack = Vec::with_capacity(16);
    let mut values = Vec::with_capacity(graph.nodes.len());
    for node_ops in &graph.nodes {
        stack.clear();
        for &op in node_ops {
            match op {
                Op::Const(n) => stack.push(n),
                Op::LoadInput => stack.push(current),
                Op::Neg => {
                    let v = stack.pop().ok_or("unsupported: stack underflow")?;
                    let r = norm_zero(-v);
                    if !r.is_finite() {
                        return Err("unsupported: non-finite result");
                    }
                    stack.push(r);
                }
                Op::Bin(b) => {
                    let rhs = stack.pop().ok_or("unsupported: stack underflow")?;
                    let lhs = stack.pop().ok_or("unsupported: stack underflow")?;
                    let r = match b {
                        BinOp::Add => lhs + rhs,
                        BinOp::Sub => lhs - rhs,
                        BinOp::Mul => lhs * rhs,
                        BinOp::Div => {
                            if rhs == 0.0 {
                                return Err("unsupported: division by zero");
                            }
                            lhs / rhs
                        }
                        BinOp::Rem => {
                            if rhs == 0.0 {
                                return Err("unsupported: modulo by zero");
                            }
                            lhs % rhs
                        }
                    };
                    if !r.is_finite() {
                        return Err("unsupported: non-finite result");
                    }
                    stack.push(norm_zero(r));
                }
                Op::Return => {
                    if stack.len() != 1 {
                        return Err("unsupported: invalid return stack");
                    }
                    current = norm_zero(stack.pop().ok_or("unsupported: stack underflow")?);
                }
            }
        }
        values.push(norm_zero(current));
    }

    Ok((norm_zero(current), values))
}

fn handle_request(
    req: Value,
    registry: &mut HashMap<String, CompiledGraph>,
) -> Result<String, &'static str> {
    let map = match req {
        Value::Obj(o) => o,
        _ => return Err("unsupported: request must be object"),
    };

    match get_str(&map, "op")? {
        "register" => {
            if map.keys().any(|k| !matches!(k.as_str(), "op" | "graphId" | "graph")) {
                return Err("unsupported: unexpected registration field");
            }
            let graph_id = get_str(&map, "graphId")?;
            if !is_valid_graph_id(graph_id) {
                return Err("unsupported: invalid graphId");
            }
            if !registry.contains_key(graph_id) && registry.len() >= MAX_GRAPHS {
                return Err("unsupported: graph registry full");
            }
            let graph_obj = get_obj(&map, "graph")?;
            let compiled = compile_graph(graph_obj)?;
            if let Some(previous) = registry.get(graph_id) {
                if previous != &compiled { return Err("unsupported: graphId collision"); }
            } else {
                registry.insert(graph_id.to_owned(), compiled);
            }
            Ok("{\"ok\":true}".to_owned())
        }
        "run_cached" => {
            for k in map.keys() {
                if !matches!(
                    k.as_str(),
                    "op" | "graphId" | "input" | "state" | "useCache" | "includeTrace"
                ) {
                    return Err("unsupported: unexpected request field");
                }
            }
            let graph_id = get_str(&map, "graphId")?;
            if !is_valid_graph_id(graph_id) {
                return Err("unsupported: invalid graphId");
            }
            let input = get_finite_f64(&map, "input")?;
            require_empty_obj_if_present(&map, "state")?;
            match map.get("useCache") {
                None | Some(Value::Bool(false)) => {}
                _ => return Err("unsupported: caching disabled"),
            }
            match map.get("includeTrace") {
                None | Some(Value::Bool(false)) => {}
                _ => return Err("unsupported: tracing disabled"),
            }
            let graph = registry
                .get(graph_id)
                .ok_or("unsupported: unknown graphId")?;
            let (result, values) = eval_graph(graph, input)?;
            let serialized = values.iter().map(|n| n.to_string()).collect::<Vec<_>>().join(",");
            Ok(format!(
                "{{\"result\":{},\"values\":[{}],\"logs\":[],\"steps\":[],\"cached\":false}}",
                result, serialized
            ))
        }
        _ => Err("unsupported: unknown op"),
    }
}

fn read_frame(r: &mut impl Read) -> Result<Option<Vec<u8>>, &'static str> {
    let mut header = [0u8; 4];
    let mut read = 0usize;
    while read < 4 {
        match r.read(&mut header[read..]) {
            Ok(0) => {
                if read == 0 {
                    return Ok(None);
                }
                return Err("unsupported: truncated frame header");
            }
            Ok(n) => read += n,
            Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
            Err(_) => return Err("unsupported: stdin read error"),
        }
    }

    let len = u32::from_le_bytes(header) as usize;
    if len > MAX_FRAME_BYTES {
        return Err("unsupported: frame too large");
    }

    let mut payload = vec![0u8; len];
    if let Err(_) = r.read_exact(&mut payload) {
        return Err("unsupported: truncated frame payload");
    }
    Ok(Some(payload))
}

fn write_frame(w: &mut impl Write, json: &str) -> io::Result<()> {
    let bytes = json.as_bytes();
    let len = (bytes.len() as u32).to_le_bytes();
    w.write_all(&len)?;
    w.write_all(bytes)?;
    w.flush()
}

fn main() {
    let stdin = io::stdin();
    let stdout = io::stdout();
    let mut reader = stdin.lock();
    let mut writer = stdout.lock();
    let mut registry: HashMap<String, CompiledGraph> = HashMap::new();

    loop {
        let payload = match read_frame(&mut reader) {
            Ok(Some(buf)) => buf,
            Ok(None) => break,
            Err(msg) => {
                let err_json = format!("{{\"error\":\"{}\"}}", msg);
                let _ = write_frame(&mut writer, &err_json);
                break;
            }
        };

        let response = match Decoder::new(&payload).decode_root() {
            Ok(val) => match handle_request(val, &mut registry) {
                Ok(ok_json) => ok_json,
                Err(msg) => format!("{{\"error\":\"{}\"}}", msg),
            },
            Err(msg) => format!("{{\"error\":\"{}\"}}", msg),
        };

        if write_frame(&mut writer, &response).is_err() {
            break;
        }
    }
}
