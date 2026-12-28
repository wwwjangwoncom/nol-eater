"""Deterministic explicit-metadata workflow routing; no persistence/model/API calls."""
import re

REPEAT_THRESHOLD=2
class WorkflowError(ValueError):
    def __init__(self,code,message):
        super().__init__(message)
        self.code=code

def fail(code,message):
    raise WorkflowError(code,message)

def validate_workflow(meta):
    if not isinstance(meta,dict) or not {'signature','completed_runs'}<=meta.keys() or set(meta)-{'signature','completed_runs','locale'}:
        fail("WORKFLOW_SCHEMA","Workflow requires signature and completed_runs; locale optional")
    signature=meta["signature"]; count=meta["completed_runs"]; locale=meta.get("locale","en")
    if not isinstance(signature,str) or not re.fullmatch(r"[a-z0-9][a-z0-9._:-]{0,127}",signature):
        fail("WORKFLOW_SCHEMA","Explicit stable signature must be a bounded lowercase identifier")
    if type(count) not in (int,float) or not 0<=count<=1000000 or count!=int(count):
        fail("WORKFLOW_SCHEMA","completed_runs must be an integer from 0 to 1000000")
    if not isinstance(locale,str) or not re.fullmatch(r"[a-z]{2,8}(?:-[A-Za-z0-9]{2,8}){0,3}",locale):
        fail("WORKFLOW_SCHEMA","Invalid locale")
    return signature,int(count),"ko" if locale.lower().split("-")[0]=="ko" else "en"

def resolve_workflow(meta,verified_ids,requested_id="auto"):
    signature,count,locale=validate_workflow(meta)
    if not isinstance(verified_ids,set) or not isinstance(requested_id,str):
        fail("WORKFLOW_SCHEMA","Invalid trusted registry or requested node")
    node_id=None;resolved_by=None
    if requested_id!="auto" and requested_id in verified_ids:
        if signature in verified_ids and signature!=requested_id:
            fail("WORKFLOW_CONFLICT","Requested node conflicts with verified workflow signature")
        node_id=requested_id;resolved_by="explicit_verified_id"
    elif signature in verified_ids:
        if requested_id!="auto" and requested_id!=signature:
            fail("WORKFLOW_CONFLICT","Requested node conflicts with verified workflow signature")
        node_id=signature;resolved_by="exact_verified_signature"
    suggestion=("놀이터에 추가할까요?" if locale=="ko" else "Add this as a reusable NOL-EATER node?") if node_id is None and count>REPEAT_THRESHOLD else None
    return dict(route="VERIFIED_REUSE" if node_id else "FIRST_TIME_BUILD_REQUIRED",node_id=node_id,resolved_by=resolved_by,
                workflow_signature=signature,completed_runs=count,repeat_threshold=REPEAT_THRESHOLD,count_source="caller_metadata_unverified",
                node_suggestion=suggestion,extra_llm_calls=0,paid_calls_authorized=False)
