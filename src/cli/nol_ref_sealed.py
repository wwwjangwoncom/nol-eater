"""Sealed, immutable, session-bound reuse handles for trusted graph results."""
import hashlib
import hmac
import secrets
import threading

from .nol_ref_runtime import _encode, _decode, _sha, _require, _demand_key

_MAX_HANDLES = 128
_MAX_BYTES = 1 << 20
_REQUIRED = ("graph_sha256", "contract_sha256", "input_sha256", "requested_outputs",
             "demand_key", "outputs", "output_sha256", "node_receipts",
             "runtime_llm_calls", "external_actions")
_REGISTRY_CAPABILITY = object()  # trusted local registry path only


def _semantic(receipt):
    for key in _REQUIRED:
        _require(key in receipt, f"missing {key}")
    snapshot={k:receipt[k] for k in _REQUIRED}
    _require(type(snapshot['runtime_llm_calls']) is int and snapshot['runtime_llm_calls']==0 and type(snapshot['external_actions']) is int and snapshot['external_actions']==0,'non-pure receipt')
    _require(snapshot['demand_key']==_demand_key(snapshot['graph_sha256'],snapshot['contract_sha256'],snapshot['input_sha256'],snapshot['requested_outputs']),'demand mismatch')
    _require(snapshot['output_sha256']==_sha(_encode(snapshot['outputs'])),'output hash mismatch')
    snapshot['nested_graph_receipts']={alias:_semantic(child) for alias,child in sorted(receipt.get('nested_graph_receipts',{}).items())}
    snapshot['active_branch_choices']=receipt.get('active_branch_choices',{})
    return snapshot


class SealedResults:
    """One instance per session; handles are not valid across instances."""

    def __init__(self):
        self._secret = secrets.token_bytes(32)
        self._sid = secrets.token_hex(8)
        self._lock = threading.RLock()
        self._store = {}
        self._revoked = False

    def _mac(self, nonce, digest):
        msg = f"{self._sid}|{nonce}|{digest}".encode("ascii")
        return hmac.new(self._secret, msg, hashlib.sha256).hexdigest()

    def _issue(self, receipt, *, capability):
        """Registry-internal: only callable with the module capability after a strict run."""
        _require(capability is _REGISTRY_CAPABILITY, "issue not permitted")
        _require(isinstance(receipt, dict), "receipt must be an object")
        for key in _REQUIRED:
            _require(key in receipt, f"missing {key}")
        _require(receipt["runtime_llm_calls"] == 0 and receipt["external_actions"] == 0,
                 "receipt must have zero llm calls and external actions")
        _require(isinstance(receipt["outputs"], dict), "outputs must be an object")
        _require(receipt["output_sha256"] == _sha(_encode(receipt["outputs"])), "output hash mismatch")
        snapshot = _semantic(receipt)
        data = _encode(snapshot)
        _require(isinstance(data, bytes) and len(data) <= _MAX_BYTES, "receipt too large")
        digest = _sha(data)
        with self._lock:
            _require(not self._revoked, "session revoked")
            _require(len(self._store) < _MAX_HANDLES, "handle limit reached")
            nonce = secrets.token_hex(16)
            self._store[nonce] = (data, digest)
            return f"sr1.{self._sid}.{nonce}.{self._mac(nonce, digest)}"

    def reuse(self, handle, expected_graph_sha256, expected_input_sha256, requested_outputs):
        _require(isinstance(handle, str) and len(handle) < 256, "bad handle")
        parts = handle.split(".")
        _require(len(parts) == 4 and parts[0] == "sr1" and parts[1] == self._sid, "wrong session handle")
        with self._lock:
            _require(not self._revoked, "session revoked")
            entry = self._store.get(parts[2])
        _require(entry is not None, "unknown or revoked handle")
        data, digest = entry
        _require(hmac.compare_digest(parts[3], self._mac(parts[2], digest)), "handle mac mismatch")
        _require(hmac.compare_digest(_sha(data), digest), "sealed bytes mutated")
        receipt = _decode(data)
        _require(type(requested_outputs) in (list,tuple) and all(type(x) is str for x in requested_outputs) and len(set(requested_outputs))==len(requested_outputs), "invalid demand")
        wanted = sorted(requested_outputs)
        _require(receipt["graph_sha256"] == expected_graph_sha256, "graph mismatch")
        _require(receipt["input_sha256"] == expected_input_sha256, "input mismatch")
        _require(receipt["requested_outputs"] == wanted, "requested outputs mismatch")
        _require(receipt["demand_key"] == _demand_key(receipt["graph_sha256"], receipt["contract_sha256"], receipt["input_sha256"], wanted),
                 "demand mismatch")
        _require(receipt["output_sha256"] == _sha(_encode(receipt["outputs"])), "output hash mismatch")
        return dict(receipt,status="SEALED_REUSE",current_disk_verified=False,new_execution=False,
                    snapshot_sha256=digest)

    def revoke_all(self):
        """Call on detach: invalidates every handle and the session itself."""
        with self._lock:
            self._revoked = True
            self._store.clear()
