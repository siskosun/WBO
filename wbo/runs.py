from __future__ import annotations
import json,os,uuid
from datetime import datetime,timezone
from pathlib import Path
from .workflow import load_workflow,validate_workflow

def _now():return datetime.now(timezone.utc).replace(microsecond=0).isoformat()
def _events_path(workspace):
    path=workspace/".wbo"/"runs.jsonl";path.parent.mkdir(parents=True,exist_ok=True);return path
def _read_events(workspace):
    path=_events_path(workspace)
    if not path.exists():return []
    events=[]
    for number,line in enumerate(path.read_text(encoding="utf-8").splitlines(),1):
        if line.strip():
            try:events.append(json.loads(line))
            except json.JSONDecodeError as exc:raise ValueError(f"Corrupt run log at line {number}") from exc
    return events
def _append(workspace,event):
    with _events_path(workspace).open("a",encoding="utf-8") as handle:
        handle.write(json.dumps(event,ensure_ascii=False)+"\n");handle.flush();os.fsync(handle.fileno())
def _run_events(workspace,run_id):
    events=[event for event in _read_events(workspace) if event.get("run_id")==run_id]
    if not events or events[0].get("event")!="run_started":raise ValueError(f"Unknown run: {run_id}")
    return events
def _load_run_workflow(workspace,run_event):
    root=(workspace/"workflows").resolve();path=(workspace/run_event["workflow_path"]).resolve()
    if not path.is_relative_to(root):raise ValueError("Workflow path escapes workspace.")
    data=load_workflow(path);errors=validate_workflow(data,workspace)
    if errors:raise ValueError("Workflow is no longer valid: "+"; ".join(errors))
    return data
def start_run(workspace,workflow_ref,input_refs=None):
    root=(workspace/"workflows").resolve();candidate=(root/workflow_ref).resolve()
    if not candidate.is_relative_to(root) or not candidate.is_file():raise ValueError("Workflow must be an existing file under workflows/.")
    data=load_workflow(candidate);errors=validate_workflow(data,workspace)
    if errors:raise ValueError("Invalid workflow: "+"; ".join(errors))
    event={"at":_now(),"event":"run_started","run_id":uuid.uuid4().hex,"workflow_id":data["id"],"workflow_version":str(data["version"]),"workflow_path":candidate.relative_to(workspace).as_posix(),"input_refs":input_refs or []}
    _append(workspace,event);return event
def record_step(workspace,run_id,step_id,status,summary="",output_ref="",approval_confirmed=False):
    if status not in {"started","completed","failed","skipped"}:raise ValueError("Invalid step status.")
    events=_run_events(workspace,run_id)
    if any(event.get("event")=="run_finished" for event in events):raise ValueError("Run is already finished.")
    data=_load_run_workflow(workspace,events[0]);steps=data["steps"]
    step_index=next((i for i,step in enumerate(steps) if step.get("id")==step_id),None)
    if step_index is None:raise ValueError(f"Unknown workflow step: {step_id}")
    step=steps[step_index]
    previous=[event for event in events if event.get("event")=="step" and event.get("step_id")==step_id]
    last=previous[-1].get("status") if previous else None
    if last in {"completed","skipped"}:raise ValueError(f"Step already terminal: {step_id}")
    if status=="started":
        if last=="started":raise ValueError(f"Step already started: {step_id}")
        latest={}
        for event in events:
            if event.get("event")=="step":latest[event["step_id"]]=event["status"]
        incomplete=[item["id"] for item in steps[:step_index] if latest.get(item["id"]) not in {"completed","skipped"}]
        if incomplete:raise ValueError("Earlier workflow steps are not complete: "+", ".join(incomplete))
    elif last!="started":
        raise ValueError(f"Step must be marked started before it can become {status}: {step_id}")
    if step.get("type")=="user_approval" and status in {"completed","skipped"} and not approval_confirmed:
        raise ValueError("A user_approval step requires explicit human confirmation; pass --approval-confirmed only after the user confirms.")
    event={"at":_now(),"event":"step","run_id":run_id,"step_id":step_id,"status":status}
    if summary:event["summary"]=summary[:2000]
    if output_ref:event["output_ref"]=output_ref
    if approval_confirmed:event["approval_confirmed"]=True
    _append(workspace,event);return event
def finish_run(workspace,run_id,status,summary=""):
    if status not in {"completed","failed","cancelled"}:raise ValueError("Invalid run status.")
    events=_run_events(workspace,run_id)
    if any(event.get("event")=="run_finished" for event in events):raise ValueError("Run is already finished.")
    if status=="completed":
        data=_load_run_workflow(workspace,events[0]);latest={}
        for event in events:
            if event.get("event")=="step":latest[event["step_id"]]=event["status"]
        incomplete=[step["id"] for step in data["steps"] if latest.get(step["id"]) not in {"completed","skipped"}]
        if incomplete:raise ValueError("Cannot complete run; unfinished steps: "+", ".join(incomplete))
    event={"at":_now(),"event":"run_finished","run_id":run_id,"status":status}
    if summary:event["summary"]=summary[:4000]
    _append(workspace,event);return event
def list_runs(workspace):
    grouped={}
    for event in _read_events(workspace):
        run_id=event.get("run_id")
        if not run_id:continue
        item=grouped.setdefault(run_id,{"run_id":run_id,"events":[]});item["events"].append(event)
        if event["event"]=="run_started":item.update({key:event.get(key) for key in ("workflow_id","workflow_version","workflow_path","at")})
        if event["event"]=="run_finished":item["status"]=event["status"]
    for item in grouped.values():
        item.setdefault("status","running");item["step_events"]=sum(event["event"]=="step" for event in item["events"])
    return sorted(grouped.values(),key=lambda item:item.get("at",""),reverse=True)
