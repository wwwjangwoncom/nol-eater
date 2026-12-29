"""Pinned, single-role deterministic contract extraction for synthetic PATEC."""
import re
DISPATCH="p_bench.patec_3way.v1"
TASK_NODES={f"p_bench.{task}_extract.v1":task for task in ("lead","notice","mail","quote")}
IDS=[DISPATCH,*TASK_NODES]
VERSION=1
CONTRACT={
 "lead":{"intent":("buy","sell"),"machine":("rolling_mill","press","slitter"),"verified":("0","1")},
 "notice":{"action":("buy","sell","award"),"state":("open","closed"),"machine":("rolling_mill","press")},
 "mail":{"purpose":("rfq","followup","spam","receipt"),"machine":("rolling_mill","press"),"attachment":("0","1")},
 "quote":{"currency":("USD","EUR"),"qty":tuple(map(str,range(1,10))),"unit":tuple(map(str,range(1000,10000,100)))},
}
def extract(task,text):
 if not isinstance(task,str) or task not in CONTRACT or not isinstance(text,str) or len(text)>4096:return "HOLD"
 c=CONTRACT[task]; d={}
 for p in text.split(";"):
  if p.count("=")!=1:return "HOLD"
  k,v=(w.strip() for w in p.split("="));k=k.lower()
  if k in d or k not in c or v not in c[k]:return "HOLD"
  d[k]=v
 if d.keys()!=c.keys():return "HOLD"
 if task=="lead":return "qualified" if (d["intent"],d["machine"],d["verified"])==("buy","rolling_mill","1") else "other"
 if task=="notice":return d["action"] if d["action"] in ("buy","sell") and d["state"]=="open" and d["machine"]=="rolling_mill" else "other"
 if task=="mail":return "opportunity" if d["purpose"] in ("rfq","followup") and d["machine"]=="rolling_mill" else "other"
 return d["currency"]+":"+str(int(d["qty"])*int(d["unit"]))
def describe(node_id):
 if node_id not in IDS:raise ValueError("Unknown node")
 return {"role":"dispatch to independent task extractors" if node_id==DISPATCH else f"synthetic {TASK_NODES[node_id]} contract extraction","version":1,"input":{"task":"string","text":"string"} if node_id==DISPATCH else {"text":"string"},"graph_refs":list(TASK_NODES) if node_id==DISPATCH else []}
def run(node_id,data):
 if node_id==DISPATCH:
  if not isinstance(data,dict) or set(data)!={"task","text"}:raise ValueError("Schema")
  task=data["task"]
  if not isinstance(task,str) or task not in CONTRACT:return {"label":"HOLD"}
  return run(f"p_bench.{task}_extract.v1",{"text":data["text"]})
 if node_id not in TASK_NODES or not isinstance(data,dict) or set(data)!={"text"}:raise ValueError("Schema")
 return {"label":extract(TASK_NODES[node_id],data["text"])}
