"""Host for explicit change transactions. Not an OS watcher."""
from pathlib import Path
from repo_dag_host import stable_snapshot
from repo_snapshot_delta import run,ID,path,sha,ordered,records
class SnapshotSession:
    def __init__(self,root,paths):
        self.root=Path(root).resolve();self.refresh(paths)
    def refresh(self,paths):
        rows=stable_snapshot(self.root,paths)
        self._prior=ordered(records(rows));self._digest=sha(self._prior)
        return {"snapshot":self._prior,"snapshot_sha256":self._digest}
    def apply(self,changes,status="unknown"):
        # Only caller-controlled transactions with complete authoritative events are eligible.
        d={"prior":self._prior,"prior_sha256":self._digest,"event_status":status,"events":[]}
        if status!="controlled_transaction":return run(ID,d)
        if type(changes) is not list or len(changes)>4096:raise ValueError("invalid changes")
        events=[];read=[];absent=[]
        for e in changes:
            if type(e) is not dict or e.get("op") not in ("upsert","delete","rename"):raise ValueError("invalid change")
            op=e["op"];p=e.get("path")
            if set(e)!=({"op","path","to"} if op=="rename" else {"op","path"}) or not path(p):raise ValueError("bad change")
            if op=="rename" and not path(e["to"]):raise ValueError("bad destination")
            if op!="upsert":absent.append(p)
            if op!="delete":read.append(e["to"] if op=="rename" else p)
            events.append(dict(e))
        def verify_absent():
            for p in absent:
                f=self.root.joinpath(*p.split("/"))
                if not f.resolve().is_relative_to(self.root) or f.exists() or f.is_symlink():raise ValueError("deletion ambiguous")
        try:
            verify_absent()
            fetched=records(stable_snapshot(self.root,read)) if read else {}
            verify_absent()
            for e in events:
                if e["op"]!="delete":e["source"]=fetched[e["to"] if e["op"]=="rename" else e["path"]]
            d["events"]=events;out=run(ID,d)
        except (OSError,ValueError):
            d["event_status"]="ambiguous";return run(ID,d)
        if out["status"]=="READY":
            self._prior=out["snapshot"]; self._digest=out["snapshot_sha256"]
        return out
    def audit(self,authoritative_paths):
        # Caller supplies full authoritative inventory; periodic audit is mandatory in live integration.
        actual=ordered(records(stable_snapshot(self.root,authoritative_paths)))
        return {"matches":sha(actual)==self._digest,"full_snapshot_sha256":sha(actual),"prior_sha256":self._digest}
