from __future__ import annotations
import json, uuid
from datetime import datetime, timezone
from pathlib import Path
from .workflow import load_workflow, validate_workflow

def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()

def _events_path(workspace: Path) -> Path:
    path = workspace / ".wbo" / "runs.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path

def _read_events(workspace: Path) -> list[dict]:
    path = _events_path(workspace)
    if not path.exists(): return []
    events=[]
    for line_no,line in enumerate(path.read_text(encoding="utf-8").splitlines(),1):
        if not line.strip(): continue
        try: events.append(json.loads(line))
        except json.JSONDecodeError as exc: raise ValueError(f"Corrupt run log at line {line_no}") from exc
    return events

def _append(workspace: Path, event: dict) -> None:
    path=_events_path(workspace)
    with path.open("a",encoding="utf-8") as handle:
        handle.write(json.dumps(event,ensure_ascii=False)+"\n")
        handle.flush()

def start_run(workspace: Path, workflow_ref: str, input_refs: list[str] | None = None) -> dict:
    candidate=(workspace/"workflows"/workflow_ref).resolve()
    if not candidate.is_relative_to((workspace/"workflows").resolve()) or not candidate.is_file():
        raise ValueError("Workflow must be an existing file under workflows/.")
    data=load_workflow(candidate)
    errors=validate_workflow(data,workspace)
    if errors: raise ValueError("Invalid workflow: "+"; ".join(errors))
    run_id=uuid.uuid4().hex
    event={"at":_now(),"event":"run_started","run_id":run_id,"workflow_id":data["id"],"workflow_version":str(data["version"]),"workflow_path":candidate.relative_to(workspace).as_posix(),"input_refs":input_refs or []}
    _append(workspace,event)
    return event

def record_step(workspace: Path, run_id: str, step_id: str, status: str, summary: str = "", output_ref: str = "") -> dict:
    if status not in {"started","completed","failed","skipped"}: raise ValueError("Step status must be started, completed, failed, or skipped.")
    events=[e for e in _read_events(workspace) if e.get("run_id")==run_id]
    if not events or events[0].get("event")!="run_started": raise ValueError(f"Unknown run: {run_id}")
    if any(e.get("event")=="run_finished" for e in events): raise ValueError("Run is already finished.")
    start=events[0]
    wf=load_workflow(workspace/start["workflow_path"])
    step_ids={s.get("id") for s in wf.get("steps",[]) if isinstance(s,dict)}
    if step_id not in step_ids: raise ValueError(f"Unknown workflow step: {step_id}")
    previous=[e for e in events if e.get("event")=="step" and e.get("step_id")==step_id]
    last=previous[-1].get("status") if previous else None
    if last in {"completed","skipped"}: raise ValueError(f"Step already terminal: {step_id}")
    if status=="started" and last=="started": raise ValueError(f"Step already started: {step_id}")
    event={"at":_now(),"event":"step","run_id":run_id,"step_id":step_id,"status":status}
    if summary:event["summary"]=summary[:2000]
    if output_ref:event["output_ref"]=output_ref
    _append(workspace,event)
    return event

def finish_run(workspace: Path, run_id: str, status: str, summary: str = "") -> dict:
    if status not in {"completed","failed","cancelled"}: raise ValueError("Run status must be completed, failed, or cancelled.")
    events=[e for e in _read_events(workspace) if e.get("run_id")==run_id]
    if not events or events[0].get("event")!="run_started": raise ValueError(f"Unknown run: {run_id}")
    if any(e.get("event")=="run_finished" for e in events): raise ValueError("Run is already finished.")
    if status=="completed":
        wf=load_workflow(workspace/events[0]["workflow_path"])
        latest={}
        for event in events:
            if event.get("event")=="step": latest[event["step_id"]]=event["status"]
        incomplete=[s["id"] for s in wf["steps"] if latest.get(s["id"]) not in {"completed","skipped"}]
        if incomplete: raise ValueError("Cannot complete run; unfinished steps: "+", ".join(incomplete))
    event={"at":_now(),"event":"run_finished","run_id":run_id,"status":status}
    if summary:event["summary"]=summary[:4000]
    _append(workspace,event)
    return event

def list_runs(workspace: Path) -> list[dict]:
    grouped={}
    for event in _read_events(workspace):
        rid=event.get("run_id")
        if not rid: continue
        item=grouped.setdefault(rid,{"run_id":rid,"events":[]})
        item["events"].append(event)
        if event["event"]=="run_started": item.update({k:event.get(k) for k in ("workflow_id","workflow_version","workflow_path","at")})
        if event["event"]=="run_finished": item["status"]=event["status"]
    for item in grouped.values():
        item.setdefault("status","running")
        item["step_events"]=sum(e["event"]=="step" for e in item["events"])
    return sorted(grouped.values(),key=lambda x:x.get("at",""),reverse=True)
