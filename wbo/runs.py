from __future__ import annotations

import hashlib,json,math,os,re,shutil,sys,uuid
from datetime import datetime,timezone
from functools import wraps
from unicodedata import normalize
import yaml
from .util import atomic_write_text,file_lock,safe_path,sha256_file,write_json
from .metrics import load_metrics_catalog
from .plugins import disabled_plugin_ids, load_workspace_policy, lock_path, resolve_skill_dir, resolve_workflow_file, validate_active_plugin_set
from .filesystem import ignore_platform_metadata
from .report_numeric import validate_report_manifest
from .delivery_checks import archive_verified_manifests, verify_delivery
from .step_artifacts import action_input_names, artifact_issue, issue, json_output_sha256, publish_artifacts, stage_descriptors
from .workflow import declared_delivery_manifests, declared_numeric_manifest, is_action_json_value, is_report_output, load_workflow, validate_workflow

def _now():return datetime.now(timezone.utc).replace(microsecond=0).isoformat()
def _events_path(workspace):
    path=safe_path(workspace,".wbo/runs.jsonl");path.parent.mkdir(parents=True,exist_ok=True);return path
def _locked(fn):
    @wraps(fn)
    def wrapped(workspace,*args,**kwargs):
        with file_lock(_events_path(workspace)):
            return fn(workspace,*args,**kwargs)
    return wrapped
def _hash_event(event):
    return hashlib.sha256(json.dumps(event,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()
def _read_events(workspace):
    path=_events_path(workspace)
    if not path.exists():return []
    events=[];previous="0"*64;chained=False
    for number,line in enumerate(path.read_text(encoding="utf-8").split("\n"),1):
        if not line.strip():continue
        try:event=json.loads(line)
        except json.JSONDecodeError as exc:raise ValueError(f"Corrupt run log at line {number}") from exc
        if "event_sha256" in event:
            payload={k:v for k,v in event.items() if k!="event_sha256"}
            if payload.get("prev_sha256")!=previous or _hash_event(payload)!=event["event_sha256"]:
                raise ValueError(f"Run log hash chain invalid at line {number}")
            previous=event["event_sha256"];chained=True
        elif chained:raise ValueError(f"Unchained event after hash chain at line {number}")
        else:previous=_hash_event(event)
        events.append(event)
    return events
def _append(workspace,event):
    existing=_read_events(workspace)
    event["prev_sha256"]=existing[-1].get("event_sha256",_hash_event(existing[-1])) if existing else "0"*64
    event["event_sha256"]=_hash_event(event)
    with _events_path(workspace).open("a",encoding="utf-8",newline="\n") as handle:
        handle.write(json.dumps(event,ensure_ascii=False)+"\n");handle.flush();os.fsync(handle.fileno())
    return event
def _run_events(workspace,run_id):
    if not re.fullmatch(r"[0-9a-f]{32}",run_id):raise ValueError("Invalid run ID")
    events=[e for e in _read_events(workspace) if e.get("run_id")==run_id]
    if not events or events[0].get("event")!="run_started":raise ValueError(f"Unknown run: {run_id}")
    return events
def _load_snapshot(workspace,start):
    if not start.get("snapshot_path"):raise ValueError("Legacy run has no immutable snapshot; cancel it and start a new run.")
    path=safe_path(workspace,start["snapshot_path"])
    if not path.is_file() or sha256_file(path)!=start["workflow_sha256"]:raise ValueError("Workflow snapshot hash mismatch")
    data=load_workflow(path)
    errors=validate_workflow(data,None)
    if errors:raise ValueError("Invalid workflow snapshot: "+"; ".join(errors))
    for name,relative in start.get("input_snapshots",{}).items():
        source=safe_path(workspace,relative)
        if not source.is_file() or sha256_file(source)!=start["input_sha256"][name]:
            raise ValueError(f"Input snapshot changed: {name}")
    for relative,expected in start.get("script_sha256",{}).items():
        script=safe_path(workspace,relative)
        if not script.is_file() or sha256_file(script)!=expected:raise ValueError(f"Workflow script changed: {relative}")
    for relative,expected in start.get("plugin_asset_sha256",{}).items():
        asset=safe_path(workspace,relative)
        if not asset.is_file() or sha256_file(asset)!=expected:raise ValueError(f"Archived plugin asset changed: {relative}")
    return data


def _load_metrics_snapshot(workspace, start):
    relative = f".wbo/runs/{start['run_id']}/metrics-catalog.json"
    expected = start.get("plugin_asset_sha256", {}).get(relative)
    if expected is None:
        # Older runs with purely numeric checks can finish without a catalog.
        return {"metrics": {}, "errors": ["No metric snapshot for this run. Start a new run to use authoritative metrics."]}, None
    path = safe_path(workspace, relative)
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("Run metric snapshot hash mismatch")
    metrics = json.loads(data)
    if not isinstance(metrics, dict):
        raise ValueError("Run metric snapshot must contain a metric catalog")
    return {"metrics": metrics, "errors": [], "disabled_plugins": start.get("disabled_metric_plugins", ())}, expected


def _latest(events):
    latest = {}
    for event in events:
        if event.get("event") == "step":
            for step_id in event.get("invalidated_steps", ()):
                latest.pop(step_id, None)
            latest[event["step_id"]] = event
    return latest


def _retryable_outputs(events, latest):
    rejected = {event["completion_event_sha256"] for event in events
                if event.get("event") == "output_check_rejected"}
    if not rejected:
        return []
    return [sid for sid, step in latest.items()
            if step["status"] == "completed" and (step.get("event_sha256") or _hash_event(step)) in rejected]


def _report_rejection(workspace, events, latest, completed, message):
    sid = completed["step_id"]
    rid = completed["run_id"]
    if sid not in _retryable_outputs(events, latest):
        completion_hash = completed.get("event_sha256") or _hash_event(completed)
        _append(workspace, {"at": _now(), "event": "output_check_rejected", "run_id": rid,
                            "step_id": sid, "completion_event_sha256": completion_hash, "reason": message[:2000]})
    return ValueError(f"{message}. If the report needs correction, use wbo run step {rid} {sid} --status started.")


def _active(events):
    if any(e.get("event")=="run_finished" for e in events):raise ValueError("Run is already finished.")
def _output_path(workspace,declared,run_id):
    relative=declared.replace("\\","/").replace("{{run_id}}",run_id).replace("{{run_id_short}}",run_id[:8]).replace("{{date}}",_now()[:10])
    requested=safe_path(workspace,relative)
    root=safe_path(workspace,"outputs")
    if not requested.is_relative_to(root) or requested==root:raise ValueError("Output must be under outputs/")
    run_root=root/"runs"/run_id
    path=requested if requested.is_relative_to(run_root) else run_root/requested.relative_to(root)
    return safe_path(workspace,path)
def _check_manifest_path(workspace, declared, run_id, kind):
    normalized = declared.replace("\\", "/")
    if normalized.startswith("outputs/"):
        requested = _output_path(workspace, normalized, run_id)
    else:
        relative = normalized.replace("{{run_id}}", run_id).replace("{{run_id_short}}", run_id[:8]).replace("{{date}}", _now()[:10])
        requested = safe_path(workspace, relative)
        checks_root = safe_path(workspace, "report-checks")
        if not requested.is_relative_to(checks_root) or requested == checks_root:
            raise ValueError(f"{kind} manifest must be under report-checks/ or outputs/")
    if not requested.name.endswith((f".{kind}.yaml", f".{kind}.yml")):
        raise ValueError(f"{kind} manifest must end with .{kind}.yaml or .{kind}.yml")
    return safe_path(workspace, requested)


def _numeric_manifest_path(workspace, declared, run_id):
    return _check_manifest_path(workspace, declared, run_id, "numeric")

def _claim_run_path(claimed, path, kind):
    # Reject filenames that alias on case-insensitive or normalization-insensitive volumes.
    if ":" in path:
        raise ValueError(f"Resolved {kind} path contains a colon: {path!r}")
    if any(part.endswith((".", " ")) for part in path.split("/")):
        raise ValueError(f"Resolved {kind} path contains a component ending in a dot or space: {path!r}")
    key = normalize("NFC", normalize("NFC", path).casefold())
    if key in claimed:
        raise ValueError(f"Duplicate resolved {kind} path: {path!r} conflicts with {claimed[key]!r}")
    claimed[key] = path


def _typed_value(value,kind):
    if kind=="text":return str(value)
    if kind=="number":
        n=float(value)
        if not math.isfinite(n):raise ValueError("Non-finite numeric input")
        return int(n) if n.is_integer() else n
    if kind=="boolean":
        if str(value).lower() not in {"true","false"}:raise ValueError("Boolean input must be true or false")
        return str(value).lower()=="true"
    if kind=="json":return json.loads(value) if isinstance(value,str) else value
    raise ValueError(f"Unsupported input type: {kind}")

@_locked
def start_run(workspace,workflow_ref,inputs=None):
    lpath = lock_path(workspace)
    initial_lock_sha = sha256_file(lpath) if lpath.is_file() else None
    workspace_policy = load_workspace_policy(workspace)
    plugin_state=validate_active_plugin_set(workspace, workspace_policy=workspace_policy)
    if not plugin_state["ok"]:
        raise ValueError("Active plugin set is invalid: "+"; ".join(plugin_state["errors"]))
    candidate,wf_plugin_id,wf_display_ref=resolve_workflow_file(workspace,workflow_ref)
    data=load_workflow(candidate)
    errors=validate_workflow(data,workspace,plugin_id=wf_plugin_id,workspace_policy=workspace_policy)
    if errors:raise ValueError("Invalid workflow: "+"; ".join(errors))
    definitions={x["id"]:x for x in data.get("inputs",[])}
    supplied=inputs or {}
    if not isinstance(supplied,dict):raise ValueError("Use typed inputs as KEY=VALUE.")
    if set(supplied)-set(definitions):raise ValueError("Unknown workflow input(s): "+", ".join(sorted(set(supplied)-set(definitions))))
    rid=uuid.uuid4().hex;run_dir=safe_path(workspace,f".wbo/runs/{rid}")
    run_dir.mkdir(parents=True,exist_ok=False)
    resolved={};hashes={};snapshots={};source_paths={};scripts={};outputs={};numeric_manifests={};plugin_assets={}
    numeric_requirements = {}
    delivery_manifests = {"quality": {}, "evidence": {}}
    claimed_paths = {}
    try:
        for name,item in definitions.items():
            if name not in supplied and "default" not in item:
                if item.get("required",False):raise ValueError(f"Missing required workflow input: {name}")
                continue
            value=supplied.get(name,item.get("default"));kind=item.get("type","text")
            if item.get("required",False) and (value is None or value==""):raise ValueError(f"Empty required workflow input: {name}")
            if kind=="path":
                source=safe_path(workspace,str(value))
                if not source.is_file():raise ValueError(f"Path input must be an existing workspace file: {name}")
                target=run_dir/"inputs"/name/source.name;target.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(source,target);hashes[name]=sha256_file(target)
                if sha256_file(source)!=hashes[name]:raise ValueError(f"Input changed while snapshotting: {name}")
                snapshots[name]=target.relative_to(workspace).as_posix()
                source_paths[name]=source.relative_to(workspace).as_posix();resolved[name]=snapshots[name]
            elif kind=="secret":
                if not str(value).startswith("@env:"):raise ValueError("Secret inputs must use @env:VARIABLE_NAME")
                env=str(value)[5:]
                if not env or not os.environ.get(env):raise ValueError(f"Missing secret environment variable for {name}")
                resolved[name]={"redacted":True,"environment_variable":env}
            else:resolved[name]=_typed_value(value,kind)
        for step in data["steps"]:
            if step["type"] == "action":
                for name in sorted(action_input_names(step)):
                    if name not in resolved:
                        raise ValueError(f"Missing action input: {name}")
                    if not is_action_json_value(resolved[name]):
                        raise ValueError(f"Action input {name!r} must be JSON with string object keys.")
            if step["type"]=="output":
                path=_output_path(workspace,step["path"],rid).relative_to(workspace).as_posix()
                _claim_run_path(claimed_paths, path, "output")
                outputs[step["id"]]=path
                for kind, declared in declared_delivery_manifests(step).items():
                    mpath = _check_manifest_path(workspace, declared, rid, kind).relative_to(workspace).as_posix()
                    _claim_run_path(claimed_paths, mpath, f"{kind} manifest")
                    delivery_manifests[kind][step["id"]] = mpath
                declared_manifest=declared_numeric_manifest(step)
                if declared_manifest is not None:
                    mpath=_numeric_manifest_path(workspace,declared_manifest,rid).relative_to(workspace).as_posix()
                    _claim_run_path(claimed_paths, mpath, "numeric manifest")
                    numeric_manifests[step["id"]]=mpath
                    required_ids = step.get("required_metric_ids", [])
                    if required_ids or (workspace_policy["require_authoritative_metrics_for_outputs"] and is_report_output(step)):
                        numeric_requirements[step["id"]] = {"require_metrics": True, "required_metric_ids": required_ids}
            if step["type"]=="local_script":
                path=safe_path(workspace,step["path"].replace("\\","/"));scripts[path.relative_to(workspace).as_posix()]=sha256_file(path)
            if step["type"]=="skill":
                sdir,spid=resolve_skill_dir(workspace,step["name"],default_plugin=wf_plugin_id)
                if spid is not None:
                    archived_skill=run_dir/"plugin-assets"/spid/"skills"/sdir.name
                    if not archived_skill.exists():
                        archived_skill.parent.mkdir(parents=True,exist_ok=True)
                        shutil.copytree(sdir,archived_skill,ignore=ignore_platform_metadata)
                    for item_file in sorted(archived_skill.rglob("*")):
                        if item_file.is_file():
                            plugin_assets[item_file.relative_to(workspace).as_posix()]=sha256_file(item_file)
        plugins_lock_sha=None
        if lpath.is_file():
            lock_snap=run_dir/"plugins-lock.json"
            shutil.copy2(lpath,lock_snap)
            plugins_lock_sha=sha256_file(lock_snap)
            plugin_assets[lock_snap.relative_to(workspace).as_posix()]=plugins_lock_sha
        metrics_catalog=load_metrics_catalog(workspace)
        if not metrics_catalog["ok"]:
            raise ValueError("Cannot snapshot run metrics: " + "; ".join(metrics_catalog["errors"]))
        for step_id, requirements in numeric_requirements.items():
            missing = sorted(set(requirements["required_metric_ids"]).difference(metrics_catalog["metrics"]))
            if missing:
                raise ValueError(f"Output {step_id} requires unknown metric IDs: " + ", ".join(missing))
        if metrics_catalog["metrics"] or numeric_manifests:
            metrics_snap=run_dir/"metrics-catalog.json"
            write_json(metrics_snap,metrics_catalog["metrics"])
            plugin_assets[metrics_snap.relative_to(workspace).as_posix()]=sha256_file(metrics_snap)
        disabled_metrics = disabled_plugin_ids(workspace) if numeric_manifests else ()
        current_lock_sha = sha256_file(lpath) if lpath.is_file() else None
        if initial_lock_sha != plugins_lock_sha or initial_lock_sha != current_lock_sha:
            raise ValueError("Plugin versions changed while snapshotting the run. Start it again.")
        snapshot=run_dir/"workflow.yaml";atomic_write_text(snapshot,yaml.safe_dump(data,allow_unicode=True,sort_keys=False))
        event={"at":_now(),"event":"run_started","run_id":rid,"workflow_id":data["id"],"workflow_version":str(data["version"]),"workflow_path":wf_display_ref,"workflow_plugin":wf_plugin_id,"snapshot_path":snapshot.relative_to(workspace).as_posix(),"workflow_sha256":sha256_file(snapshot),"inputs":resolved,"input_source_paths":source_paths,"input_snapshots":snapshots,"input_sha256":hashes,"script_sha256":scripts,"resolved_outputs":outputs,"resolved_numeric_manifests":numeric_manifests,"active_plugins":plugin_state["active_plugins"],"plugins_lock_sha256":plugins_lock_sha,"plugin_asset_sha256":plugin_assets}
        if any(delivery_manifests.values()):
            event["resolved_data_quality_manifests"] = delivery_manifests["quality"]
            event["resolved_evidence_manifests"] = delivery_manifests["evidence"]
        if any(step["type"] == "action" for step in data["steps"]):
            event["action_protocol"] = 1
        if numeric_requirements:
            event["numeric_requirements"] = numeric_requirements
        if disabled_metrics:
            event["disabled_metric_plugins"] = list(disabled_metrics)
        return _append(workspace,event)
    except Exception:
        shutil.rmtree(run_dir,ignore_errors=True);raise

@_locked
def approve_step(workspace,run_id,step_id,actor):
    events=_run_events(workspace,run_id);_active(events);data=_load_snapshot(workspace,events[0])
    step=next((s for s in data["steps"] if s["id"]==step_id),None)
    if not step or step["type"]!="user_approval" or _latest(events).get(step_id,{}).get("status")!="started":
        raise ValueError("Approval step must be started before approval")
    attempt=_latest(events)[step_id]["event_sha256"]
    if any(e.get("event")=="approval_granted" and e.get("step_id")==step_id and e.get("step_start_sha256")==attempt for e in events):raise ValueError("Approval already recorded")
    if not sys.stdin.isatty():raise ValueError("Approval requires an interactive terminal")
    if not actor.strip() or len(actor)>100:raise ValueError("Human actor identifier required")
    challenge=f"APPROVE {run_id[:8]} {step_id}"
    risk_level=step.get("risk_level","unspecified")
    impact=step.get("impact","")
    print(f"Risk level: {risk_level}",file=sys.stderr)
    if impact:print(f"Impact: {impact}",file=sys.stderr)
    print(f"Human approval requested: {step['prompt']}",file=sys.stderr)
    print(f"Type exactly '{challenge}' to approve: ",file=sys.stderr,end="",flush=True)
    if input().strip()!=challenge:raise ValueError("Approval not recorded")
    return _append(workspace,{"at":_now(),"event":"approval_granted","run_id":run_id,"step_id":step_id,"actor":actor,"confirmation_method":"interactive-terminal","step_start_sha256":attempt,"risk_level":risk_level,"impact":impact})

class ActionInputError(ValueError):
    def __init__(self, problem):
        self.problem = problem
        super().__init__(problem["message"])


def _action_arguments(workspace, start, step, latest):
    args = {}
    dependencies = {}
    for name, ref in step.get("args", {}).items():
        if "input" in ref:
            args[name] = start["inputs"][ref["input"]]
        elif "literal" in ref:
            args[name] = ref["literal"]
        else:
            producer, artifact_name = ref["artifact"].split(".")
            upstream = latest.get(producer, {})
            receipt = upstream.get("action_result", {})
            artifact = receipt.get("artifacts", {}).get(artifact_name)
            if upstream.get("status") != "completed" or receipt.get("outcome") != "accepted" or not artifact:
                raise ActionInputError(issue("ARTIFACT_UNAVAILABLE", f"Artifact {ref['artifact']!r} has no accepted result.", artifact=ref["artifact"]))
            problem = artifact_issue(workspace, start["run_id"], artifact)
            if problem:
                raise ActionInputError(problem)
            args[name] = artifact
            dependencies[name] = artifact
    return args, dependencies


def _action_output_receipts(workspace, start, step, latest):
    receipts = {}
    for artifact in step["artifacts"].values():
        ref = artifact.get("checks", {}).get("output_ref")
        if ref is None or ref["step"] in receipts:
            continue
        sid = ref["step"]
        completed = latest.get(sid, {})
        path_ref = start["resolved_outputs"].get(sid)
        digest = completed.get("output_sha256")
        if completed.get("status") != "completed" or not path_ref or completed.get("output_ref") != path_ref or not digest:
            raise ActionInputError(issue("OUTPUT_UNAVAILABLE", f"Output {sid!r} has no recorded completion."))
        try:
            unchanged = sha256_file(safe_path(workspace, path_ref)) == digest
        except (OSError, ValueError):
            unchanged = False
        if not unchanged:
            raise ActionInputError(issue("OUTPUT_CHANGED", f"Recorded output {sid!r} is missing or changed."))
        receipts[sid] = {"path": path_ref, "sha256": digest}
    return receipts


def _action_descriptor(run_id, step, args, started=None):
    attempt_index = started["attempt_index"] if started else None
    result = {
        "executor": step["executor"],
        "args": args,
        "artifacts": stage_descriptors(run_id, step, attempt_index),
    }
    if started:
        result["attempt"] = started["event_sha256"]
    return result


def _pending_step(steps, latest):
    return next((step for step in steps if latest.get(step["id"], {}).get("status") not in {"completed", "skipped"}), None)


@_locked
def next_run_step(workspace, run_id):
    events = _run_events(workspace, run_id)
    start = events[0]
    data = _load_snapshot(workspace, start)
    finished = next((event for event in events if event["event"] == "run_finished"), None)
    if finished:
        return {"run_id": run_id, "step_id": None, "state": "finished", "status": finished["status"]}

    latest = _latest(events)
    step = _pending_step(data["steps"], latest)
    if step is None:
        result = {"run_id": run_id, "step_id": None, "state": "ready_to_finish"}
        retryable = _retryable_outputs(events, latest)
        if retryable:
            result["retryable_outputs"] = retryable
        return result

    last = latest.get(step["id"], {})
    state = last.get("status", "ready")
    result = {"run_id": run_id, "step_id": step["id"], "step_type": step["type"], "state": state}
    if step["type"] == "output":
        sid = step["id"]
        result["output_path"] = start["resolved_outputs"][sid]
        if "required_json_fields" in step:
            result["required_json_fields"] = step["required_json_fields"]
        for field, key in (("numeric_manifest", "resolved_numeric_manifests"),
                           ("data_quality_manifest", "resolved_data_quality_manifests"),
                           ("evidence_manifest", "resolved_evidence_manifests")):
            if sid in start.get(key, {}):
                result[field] = start[key][sid]
    if step["type"] == "user_approval" and state == "started":
        if not any(
            event["event"] == "approval_granted"
            and event.get("step_id") == step["id"]
            and event.get("step_start_sha256") == last["event_sha256"]
            for event in events
        ):
            result["state"] = "waiting_approval"
    if step["type"] == "action":
        try:
            args, _ = _action_arguments(workspace, start, step, latest)
        except ActionInputError as exc:
            return {**result, "state": "blocked", "issues": [exc.problem]}
        started = last if state == "started" else None
        result.update(_action_descriptor(run_id, step, args, started))
        if state == "failed":
            result["issues"] = last["action_result"]["issues"]
    return result


def _action_reply(run_id, step_id, attempt, artifacts, problems):
    return {
        "run_id": run_id,
        "step_id": step_id,
        "attempt": attempt,
        "outcome": "rejected" if problems else "accepted",
        "artifacts": artifacts,
        "issues": problems,
    }


@_locked
def record_action_result(workspace, run_id, step_id, attempt, status, summary="", tool_receipt=""):
    if status not in {"succeeded", "failed"}:
        raise ValueError("Invalid action result status.")
    if not isinstance(attempt, str) or not re.fullmatch(r"[0-9a-f]{64}", attempt):
        raise ValueError("Invalid action attempt.")
    if len(tool_receipt) > 256:
        raise ValueError("Tool receipt must be a short identifier.")

    events = _run_events(workspace, run_id)
    start = events[0]
    data = _load_snapshot(workspace, start)
    step = next((item for item in data["steps"] if item["id"] == step_id), None)
    if step is None or step["type"] != "action":
        raise ValueError("Action result requires an action step.")

    latest = _latest(events)
    last = latest.get(step_id, {})
    stored = last.get("action_result")
    if stored and stored["attempt"] == attempt:
        return stored
    if last.get("status") != "started" or last.get("event_sha256") != attempt:
        return _action_reply(run_id, step_id, attempt, {}, [issue("STALE_ATTEMPT", "Start the action again or query its active attempt.")])
    _active(events)

    artifacts = {}
    dependencies = {}
    if status == "failed":
        problems = [issue("EXECUTION_FAILED", summary[:2000] or "The Agent host reported that execution failed.")]
    else:
        try:
            _, dependencies = _action_arguments(workspace, start, step, latest)
            output_receipts = _action_output_receipts(workspace, start, step, latest)
        except ActionInputError as exc:
            problems = [exc.problem]
        else:
            artifacts, problems = publish_artifacts(
                workspace, run_id, step, last["attempt_index"], start["inputs"], dependencies,
                output_receipts=output_receipts,
            )
    result = _action_reply(run_id, step_id, attempt, artifacts, problems)
    if tool_receipt:
        result["tool_receipt"] = tool_receipt
    if dependencies:
        result["input_artifacts"] = {
            name: {"artifact_id": artifact["artifact_id"], "sha256": artifact["sha256"]}
            for name, artifact in dependencies.items()
        }

    event = {
        "at": _now(),
        "event": "step",
        "run_id": run_id,
        "step_id": step_id,
        "status": "failed" if problems else "completed",
        "action_result": result,
    }
    if summary:
        event["summary"] = summary[:2000]
    _append(workspace, event)
    return result


@_locked
def record_step(workspace,run_id,step_id,status,summary="",output_ref=""):
    if status not in {"started","completed","failed","skipped"}:raise ValueError("Invalid step status.")
    events=_run_events(workspace,run_id);_active(events);data=_load_snapshot(workspace,events[0]);steps=data["steps"]
    index=next((i for i,s in enumerate(steps) if s["id"]==step_id),None)
    if index is None:raise ValueError(f"Unknown workflow step: {step_id}")
    step=steps[index];latest=_latest(events);last=latest.get(step_id,{}).get("status")
    is_action = step["type"] == "action"
    if is_action and (status != "started" or output_ref):
        raise ValueError("Use wbo run result to close an action attempt.")
    retry_output = (last == "completed" and status == "started" and step["type"] == "output"
                    and step_id in _retryable_outputs(events, latest))
    if last in {"completed","skipped"} and not retry_output:
        raise ValueError(f"Step already terminal: {step_id}")
    if status=="started":
        if last=="started":raise ValueError("Step already started")
        if any(latest.get(s["id"],{}).get("status") not in {"completed","skipped"} for s in steps[:index]):raise ValueError("Earlier workflow steps are not complete")
    elif last!="started":raise ValueError("Step must be marked started first")
    if status=="skipped" and (step.get("required",True) or step["type"]=="user_approval"):raise ValueError("Required or approval step cannot be skipped")
    if status=="completed" and step["type"]=="user_approval" and not any(e.get("event")=="approval_granted" and e.get("step_id")==step_id and e.get("step_start_sha256")==latest[step_id]["event_sha256"] for e in events):raise ValueError("No recorded interactive human approval for this attempt")
    event={"at":_now(),"event":"step","run_id":run_id,"step_id":step_id,"status":status}
    if retry_output:
        previous = latest[step_id]
        event["retry_of"] = previous.get("event_sha256") or _hash_event(previous)
        event["invalidated_steps"] = [s["id"] for s in steps[index + 1:] if s["id"] in latest]
    if events[0].get("action_protocol"):
        event["action_protocol"] = events[0]["action_protocol"]
    if summary:event["summary"]=summary[:2000]
    if is_action:
        args, _ = _action_arguments(workspace, events[0], step, latest)
        event["attempt_index"] = len(events)
        started = _append(workspace, event)
        return {**started, **_action_descriptor(run_id, step, args, started)}
    if step["type"]=="output" and status=="completed":
        expected=events[0]["resolved_outputs"][step_id]
        if output_ref and safe_path(workspace,output_ref)!=safe_path(workspace,expected):raise ValueError("Output reference does not match resolved output")
        output_ref=expected
    if output_ref:
        path=safe_path(workspace,output_ref);root=safe_path(workspace,"outputs")
        if not path.is_relative_to(root) or not path.is_file():raise ValueError("Output reference must be an existing file under outputs/")
        event["output_ref"] = path.relative_to(workspace).as_posix()
        if step["type"] == "output" and status == "completed" and "required_json_fields" in step:
            event["output_sha256"] = json_output_sha256(path, step["required_json_fields"])
        else:
            event["output_sha256"] = sha256_file(path)
    return _append(workspace,event)


def _check_report_output(workspace, start, step, completed, manifest, metrics_snapshot, metrics_sha):
    sid = step["id"]
    if not safe_path(workspace, manifest).is_file():
        raise ValueError(f"Missing required numeric check manifest for output {sid}: {manifest}")
    requirements = start.get("numeric_requirements", {}).get(sid, {})
    output = start["resolved_outputs"][sid]
    numeric = validate_report_manifest(workspace, manifest, require_pinned_sources=True,
                                       expected_report_path=output, metrics_snapshot=metrics_snapshot,
                                       **requirements)
    if not numeric["ok"]:
        raise ValueError(f"Numeric verification failed for output {sid} ({manifest}): " + "; ".join(numeric["errors"]))
    if (numeric["report"]["sha256"] != completed["output_sha256"]
            or sha256_file(safe_path(workspace, output)) != completed["output_sha256"]):
        raise ValueError(f"Output missing or changed since completion: {output}")
    receipt = {
        "manifest_path": manifest, "manifest_sha256": numeric["manifest_sha256"],
        "report_path": output, "report_sha256": completed["output_sha256"],
        "sources": numeric["sources"], "summary": numeric["summary"],
    }
    if metrics_sha is not None:
        receipt["metrics_catalog_sha256"] = metrics_sha
    if requirements:
        receipt["required_metric_ids"] = requirements["required_metric_ids"]

    delivery = {}
    if declared_delivery_manifests(step):
        delivery = verify_delivery(
            workspace, numeric,
            quality_path=start.get("resolved_data_quality_manifests", {}).get(sid),
            evidence_path=start.get("resolved_evidence_manifests", {}).get(sid),
            require_query_receipts=step.get("require_query_receipts") is True,
        )
    return receipt, delivery


@_locked
def finish_run(workspace,run_id,status,summary=""):
    if status not in {"completed","failed","cancelled"}:raise ValueError("Invalid run status.")
    events=_run_events(workspace,run_id);_active(events)
    numeric_verifications={}
    delivery_verifications={}
    if status=="completed":
        start = events[0]
        data=_load_snapshot(workspace,start);latest=_latest(events)
        incomplete=[s["id"] for s in data["steps"] if latest.get(s["id"],{}).get("status") not in {"completed","skipped"}]
        if incomplete:raise ValueError("Cannot complete run; unfinished steps: "+", ".join(incomplete))
        required_manifests=dict(start.get("resolved_numeric_manifests",{}))
        for step in data["steps"]:
            if step["type"]=="output" and step["id"] not in required_manifests:
                declared_manifest=declared_numeric_manifest(step)
                if declared_manifest is not None:
                    required_manifests[step["id"]]=_numeric_manifest_path(workspace,declared_manifest,run_id).relative_to(workspace).as_posix()
        if required_manifests:
            metrics_snapshot, metrics_sha = _load_metrics_snapshot(workspace, start)
        for step in data["steps"]:
            e=latest[step["id"]]
            if step["type"] == "action":
                receipt = e.get("action_result", {})
                artifacts = receipt.get("artifacts", {})
                if e["status"] != "completed" or receipt.get("outcome") != "accepted" or set(artifacts) != set(step["artifacts"]):
                    raise ValueError(f"Action {step['id']!r} has no accepted result.")
                for artifact in artifacts.values():
                    problem = artifact_issue(workspace, run_id, artifact)
                    if problem:
                        raise ActionInputError(problem)
            if step["type"]=="output" and e["status"]=="completed" and not e.get("output_sha256"):raise ValueError("Output not recorded")
            if e.get("output_sha256") and e["status"]=="completed":
                path=safe_path(workspace,e["output_ref"])
                if not path.is_file() or sha256_file(path) != e["output_sha256"]:
                    reason = f"Output missing or changed since completion: {e['output_ref']}"
                    if step["type"] == "output" and step["id"] in required_manifests:
                        raise _report_rejection(workspace, events, latest, e, reason)
                    raise ValueError(reason)
            if step["type"] == "output" and e["status"] == "completed" and declared_delivery_manifests(step):
                if step["id"] not in required_manifests:
                    raise ValueError("Delivery gates require numeric verification")
                for kind in declared_delivery_manifests(step):
                    key = "resolved_data_quality_manifests" if kind == "quality" else "resolved_evidence_manifests"
                    if step["id"] not in start.get(key, {}):
                        raise ValueError(f"Missing frozen {kind} manifest path; start a new run")
            sid = step["id"]
            if step["type"] == "output" and e["status"] == "completed" and sid in required_manifests:
                try:
                    receipt, delivery = _check_report_output(
                        workspace, start, step, e, required_manifests[sid], metrics_snapshot, metrics_sha)
                except ValueError as exc:
                    raise _report_rejection(workspace, events, latest, e, str(exc)) from exc
                numeric_verifications[sid] = receipt
                if delivery:
                    delivery_verifications[sid] = delivery
        archive_verified_manifests(workspace, run_id, data["steps"], numeric_verifications, delivery_verifications)
    event={"at":_now(),"event":"run_finished","run_id":run_id,"status":status}
    if events[0].get("action_protocol"):
        event["action_protocol"] = events[0]["action_protocol"]
    if numeric_verifications:event["numeric_verifications"]=numeric_verifications
    if delivery_verifications:event["delivery_verifications"]=delivery_verifications
    if summary:event["summary"]=summary[:4000]
    return _append(workspace,event)

@_locked
def show_run(workspace,run_id):
    events=_run_events(workspace,run_id);start=events[0]
    data=_load_snapshot(workspace,start);latest=_latest(events)
    finish=next((e for e in events if e.get("event")=="run_finished"),None)
    pending = None if finish else _pending_step(data["steps"], latest)
    return {
        **start,
        "status": finish["status"] if finish else "running",
        "next_step": pending["id"] if pending else None,
        "events": events,
    }

@_locked
def list_runs(workspace):
    grouped={}
    for e in _read_events(workspace):
        rid=e.get("run_id")
        if not rid:continue
        item=grouped.setdefault(rid,{"run_id":rid,"events":[]});item["events"].append(e)
        if e["event"]=="run_started":item.update({k:e.get(k) for k in ("workflow_id","workflow_version","workflow_path","at")})
        if e["event"]=="run_finished":item["status"]=e["status"]
    for item in grouped.values():
        item.setdefault("status","running");item["step_events"]=sum(e["event"]=="step" for e in item["events"])
    return sorted(grouped.values(),key=lambda item:item.get("at",""),reverse=True)

@_locked
def anchor_runs(workspace):
    """Return the current run-log chain tip for an external Git checkpoint."""
    events=_read_events(workspace)
    tip=events[-1].get("event_sha256",_hash_event(events[-1])) if events else "0"*64
    return {"event_count":len(events),"tip_sha256":tip,"anchored_at":_now()}
