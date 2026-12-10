from pathlib import Path
import json
import re
import yaml

from .filesystem import is_platform_metadata
from .metrics import METRIC_ID_RE
from .step_artifacts import artifact_spec_errors, valid_json_fields
from .util import safe_path

ALLOWED={"skill","agent_task","user_approval","local_script","tool_call","output","action"}
INPUT_TYPES={"text","path","number","boolean","json","secret"}
IDENTIFIER=re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,100}$")
SKILL_REF=re.compile(r"^(?:[a-z][a-z0-9-]{1,31}:)?[A-Za-z0-9][A-Za-z0-9_-]{0,100}$")
TOOL_REF=re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
PLACEHOLDERS={"{{run_id}}","{{run_id_short}}","{{date}}"}
REPORT_OUTPUT_SUFFIXES=(".md",".markdown",".txt",".docx",".pptx",".pdf",".xlsx")

def is_report_output(step):
    path = step.get("path")
    return isinstance(path, str) and path.lower().endswith(REPORT_OUTPUT_SUFFIXES)


def declared_numeric_manifest(step:dict):
    manifest=step.get("numeric_manifest")
    if isinstance(manifest,str) and manifest.strip():
        return manifest.replace("\\","/")
    if step.get("require_numeric_check") is True and isinstance(step.get("path"),str) and step["path"].strip():
        raw=step["path"].replace("\\","/")
        base,dot,ext=raw.rpartition(".")
        stem=base if dot and "/" not in ext else raw
        return stem+".numeric.yaml"
    return None

DELIVERY_MANIFESTS = (
    ("quality", "require_data_quality_check", "data_quality_manifest"),
    ("evidence", "require_evidence_check", "evidence_manifest"),
)


def declared_delivery_manifests(step):
    return {kind: step[field].replace("\\", "/") for kind, flag, field in DELIVERY_MANIFESTS
            if step.get(flag) is True and isinstance(step.get(field), str)}


def _delivery_errors(step, workspace):
    errors = []
    for kind, flag, field in DELIVERY_MANIFESTS:
        if flag in step and type(step[flag]) is not bool:
            errors.append(f"{flag} must be boolean")
        if field in step and step.get(flag) is not True:
            errors.append(f"{field} requires {flag}: true")
        if step.get(flag) is not True:
            continue
        if declared_numeric_manifest(step) is None:
            errors.append(f"{flag} requires numeric verification")
        value = step.get(field)
        if not isinstance(value, str) or not value.strip():
            errors.append(f"{flag} requires {field}")
            continue
        normalized = value.replace("\\", "/")
        check = normalized.replace("{{run_id}}", "run-id").replace("{{run_id_short}}", "runid").replace("{{date}}", "date")
        if (not check.startswith(("report-checks/", "outputs/")) or ".." in check.split("/")
                or "{" in check or "}" in check or not check.endswith((f".{kind}.yaml", f".{kind}.yml"))):
            errors.append(f"{field} must be a *.{kind}.yaml or *.{kind}.yml file under report-checks/ or outputs/")
        elif workspace is not None:
            try:
                safe_path(workspace, check)
            except ValueError as exc:
                errors.append(f"Invalid {field}: {exc}")
    if "require_query_receipts" in step and type(step["require_query_receipts"]) is not bool:
        errors.append("require_query_receipts must be boolean")
    if step.get("require_query_receipts") is True and step.get("require_data_quality_check") is not True:
        errors.append("require_query_receipts requires the data quality gate")
    return errors


def load_workflow(path:Path):
    data=yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data,dict):raise ValueError("Workflow must be a YAML mapping")
    return data

def is_action_json_value(value):
    try:
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False)
        encoded.encode("utf-8")
        return json.loads(encoded) == value
    except (TypeError, ValueError, RecursionError):
        return False


def _action_errors(step, input_types, earlier_actions, earlier_outputs):
    errors = []
    artifacts = step.get("artifacts")
    unexpected = set(step) - {"id", "type", "required", "executor", "args", "artifacts"}
    if unexpected:
        errors.append(f"unknown action fields: {', '.join(sorted(map(str, unexpected)))}")
    if step.get("required", True) is not True:
        errors.append("action steps must be required")

    executor = step.get("executor")
    kind = executor.get("kind") if isinstance(executor, dict) else None
    if kind == "tool":
        name = executor.get("name")
        if set(executor) != {"kind", "name"} or not isinstance(name, str) or not TOOL_REF.fullmatch(name):
            errors.append("tool executor requires a tool identifier in name")
    elif kind == "agent":
        instruction = executor.get("instruction")
        if set(executor) != {"kind", "instruction"} or not isinstance(instruction, str) or not instruction.strip():
            errors.append("agent executor requires a non-empty instruction")
    else:
        errors.append("executor kind must be tool or agent")

    args = step.get("args", {})
    if not isinstance(args, dict):
        errors.append("args must be a mapping")
    else:
        for name, ref in args.items():
            if not isinstance(name, str) or not IDENTIFIER.fullmatch(name):
                errors.append("invalid action argument name")
                continue
            if not isinstance(ref, dict) or len(ref) != 1:
                errors.append(f"argument {name} must use exactly one input, artifact or literal reference")
                continue
            selector, value = next(iter(ref.items()))
            if selector == "input":
                if not isinstance(value, str) or value not in input_types or input_types[value] == "secret":
                    errors.append(f"argument {name} must refer to a declared non-secret input")
            elif selector == "artifact":
                producer, _, artifact = value.partition(".") if isinstance(value, str) else ("", "", "")
                if artifact not in earlier_actions.get(producer, set()):
                    errors.append(f"argument {name} must refer to a declared artifact of an earlier action")
            elif selector == "literal":
                if not is_action_json_value(value):
                    errors.append(f"argument {name} literal must be JSON with string object keys")
            else:
                errors.append(f"argument {name} has an unknown reference selector")

    if not isinstance(artifacts, dict) or not artifacts:
        errors.append("action requires a non-empty artifacts mapping")
        return errors, set()

    names = set()
    for name, spec in artifacts.items():
        if not isinstance(name, str) or not IDENTIFIER.fullmatch(name):
            errors.append("invalid artifact name")
            continue
        names.add(name)
        errors.extend(f"artifact {name}: {error}" for error in artifact_spec_errors(spec, input_types, earlier_outputs))
    return errors, names


def validate_workflow(data,workspace=None,*,plugin_id=None,workspace_policy=None):
    errors=[]
    if workspace is not None and workspace_policy is None:
        from .plugins import load_workspace_policy

        try:
            workspace_policy = load_workspace_policy(workspace)
        except (OSError, ValueError, yaml.YAMLError) as exc:
            errors.append(f"Workspace policy error: {exc}")
    workspace_policy = workspace_policy or {}
    require_report_manifest = (
        workspace_policy.get("require_numeric_checks_for_outputs", False)
        or workspace_policy.get("require_authoritative_metrics_for_outputs", False)
    )
    for key in ("id","name","version","description"):
        if not str(data.get(key,"")).strip():errors.append(f"Missing required field: {key}")
    inputs=data.get("inputs",[])
    if not isinstance(inputs,list):errors.append("inputs must be a list");inputs=[]
    seen=set()
    input_types = {}
    for i,item in enumerate(inputs,1):
        if not isinstance(item,dict):errors.append(f"Input {i} must be a mapping");continue
        ident=item.get("id")
        if not isinstance(ident,str) or not IDENTIFIER.fullmatch(ident) or ident in seen:
            errors.append(f"Invalid or duplicate input id: {ident}")
        else:seen.add(ident)
        if not isinstance(item.get("type","text"),str) or item.get("type","text") not in INPUT_TYPES:errors.append(f"Input {i} unsupported type")
        if "required" in item and not isinstance(item["required"],bool):errors.append(f"Input {i} required must be boolean")
        if item.get("type")=="secret" and "default" in item:errors.append(f"Input {i}: secret defaults are forbidden")
        input_type = item.get("type", "text")
        if isinstance(ident, str) and isinstance(input_type, str) and input_type in INPUT_TYPES:
            input_types[ident] = input_type
    steps=data.get("steps")
    if not isinstance(steps,list) or not steps:return errors+["steps must be a non-empty list"]
    seen=set()
    earlier_actions = {}
    earlier_outputs = set()
    for i,step in enumerate(steps,1):
        if not isinstance(step,dict):errors.append(f"Step {i} must be a mapping");continue
        sid=step.get("id");kind=step.get("type")
        if not isinstance(sid,str) or not IDENTIFIER.fullmatch(sid) or sid in seen:errors.append(f"Invalid or duplicate step id: {sid}")
        else:seen.add(sid)
        if not isinstance(kind,str) or kind not in ALLOWED:errors.append(f"Step {i} unsupported type: {kind}");continue
        if "required" in step and not isinstance(step["required"],bool):errors.append(f"Step {i} required must be boolean")
        if kind == "action":
            action_errors, artifact_names = _action_errors(step, input_types, earlier_actions, earlier_outputs)
            errors.extend(f"Step {i} {error}" for error in action_errors)
            if isinstance(sid, str):
                earlier_actions[sid] = artifact_names
            continue
        required={"skill":("name","task"),"agent_task":("instruction",),"user_approval":("prompt",),"local_script":("path",),"tool_call":("tool",),"output":("path",)}[kind]
        if kind=="user_approval":
            if "risk_level" in step and (not isinstance(step["risk_level"],str) or step["risk_level"] not in {"low","medium","high","critical"}):errors.append(f"Step {i} user_approval risk_level must be low, medium, high or critical")
            if "impact" in step and (not isinstance(step["impact"],str) or not step["impact"].strip()):errors.append(f"Step {i} user_approval impact must be a non-empty string")
        for field in required:
            if not isinstance(step.get(field),str) or not step[field].strip():errors.append(f"Step {i} {kind} requires {field}")
        if kind=="skill" and isinstance(step.get("name"),str):
            name=step["name"]
            if not SKILL_REF.fullmatch(name):errors.append(f"Step {i} references missing or out-of-workspace Skill: {name}")
            elif workspace is not None:
                try:
                    from .plugins import resolve_skill_dir
                    resolve_skill_dir(workspace,name,default_plugin=plugin_id)
                except ValueError as exc:errors.append(f"Step {i} references missing or out-of-workspace Skill: {name}: {exc}")
        if kind=="local_script":
            path=step.get("path")
            if i<2 or not isinstance(steps[i-2],dict) or steps[i-2].get("type")!="user_approval":
                errors.append(f"Step {i} local_script must immediately follow a user_approval step")
            if isinstance(path,str):
                normalized=path.replace("\\","/")
                parts=normalized.split("/")
                if ".." in parts or "{{" in normalized or not (normalized.startswith("scripts/") or (len(parts)>=4 and parts[0]=="skills" and parts[2]=="scripts")):
                    errors.append(f"Step {i} local_script must be under scripts/ or skills/*/scripts/")
                elif workspace is not None:
                    try:
                        if not safe_path(workspace,normalized).is_file():raise ValueError("Script missing")
                    except ValueError as exc:errors.append(f"Step {i} invalid local_script: {exc}")
        if "required_metric_ids" in step and kind != "output":
            errors.append(f"Step {i} required_metric_ids applies to output steps")
        delivery_fields = {field for _, flag, name in DELIVERY_MANIFESTS for field in (flag, name)} | {"require_query_receipts"}
        if kind != "output" and delivery_fields.intersection(step):
            errors.append(f"Step {i} delivery manifest settings apply only to output steps")
        if "required_json_fields" in step:
            path = step.get("path")
            if kind != "output" or not isinstance(path, str) or not path.lower().endswith(".json"):
                errors.append(f"Step {i} required_json_fields requires a .json output")
            if not valid_json_fields(step["required_json_fields"]):
                errors.append(f"Step {i} required_json_fields must map JSON field names to supported types")
        if kind=="output":
            if isinstance(sid, str) and step.get("required", True) is True:
                earlier_outputs.add(sid)
            errors.extend(f"Step {i} output: {message}" for message in _delivery_errors(step, workspace))
            required_metric_ids = step.get("required_metric_ids", [])
            if not isinstance(required_metric_ids, list) or any(
                not isinstance(metric_id, str) or not METRIC_ID_RE.fullmatch(metric_id)
                for metric_id in required_metric_ids
            ):
                errors.append(f"Step {i} output required_metric_ids must be a list of metric IDs")
            elif len(set(required_metric_ids)) != len(required_metric_ids):
                errors.append(f"Step {i} output required_metric_ids must be unique")
            if "require_numeric_check" in step and not isinstance(step["require_numeric_check"],bool):
                errors.append(f"Step {i} output require_numeric_check must be boolean")
            if "numeric_manifest" in step and (not isinstance(step["numeric_manifest"],str) or not step["numeric_manifest"].strip()):
                errors.append(f"Step {i} output numeric_manifest must be a non-empty string")
            if isinstance(step.get("path"),str):
                path=step["path"].replace("\\","/")
                if any(p not in PLACEHOLDERS for p in re.findall(r"{{[^{}]+}}",path)):
                    errors.append(f"Step {i} output path has unsupported placeholder")
                check=path.replace("{{run_id}}","run-id").replace("{{run_id_short}}","runid").replace("{{date}}","date")
                if not check.startswith("outputs/") or ".." in check.split("/") or check.endswith("/") or "{{" in check:
                    errors.append(f"Step {i} output path must be under outputs/")
                elif workspace is not None:
                    try:safe_path(workspace,check)
                    except ValueError as exc:errors.append(f"Step {i} invalid output: {exc}")
            manifest=declared_numeric_manifest(step)
            if manifest is None:
                if require_report_manifest and is_report_output(step):
                    errors.append(f"Step {i} output requires numeric_manifest or require_numeric_check under workspace policy")
                elif required_metric_ids:
                    errors.append(f"Step {i} output requires numeric_manifest or require_numeric_check with required_metric_ids")
            if manifest is not None:
                if any(p not in PLACEHOLDERS for p in re.findall(r"{{[^{}]+}}",manifest)):
                    errors.append(f"Step {i} output numeric_manifest has unsupported placeholder")
                mcheck=manifest.replace("{{run_id}}","run-id").replace("{{run_id_short}}","runid").replace("{{date}}","date")
                if (
                    not (mcheck.startswith("outputs/") or mcheck.startswith("report-checks/"))
                    or ".." in mcheck.split("/")
                    or mcheck.endswith("/")
                    or "{{" in mcheck
                    or not mcheck.endswith((".numeric.yaml",".numeric.yml"))
                ):
                    errors.append(f"Step {i} output numeric_manifest must be a *.numeric.yaml or *.numeric.yml file under report-checks/ or outputs/")
                elif workspace is not None:
                    try:safe_path(workspace,mcheck)
                    except ValueError as exc:errors.append(f"Step {i} invalid numeric_manifest: {exc}")
    return errors

def list_workflows(workspace):
    result=[];root=workspace/"workflows"
    if root.is_symlink():return [{"id":"INVALID","name":"Unsafe workflow directory","path":"workflows","ok":False,"errors":["Workflow directory must not be a symbolic link"]}]
    if root.exists():
        for path in sorted(list(root.rglob("*.yaml"))+list(root.rglob("*.yml"))):
            if is_platform_metadata(path):continue
            try:
                safe_path(workspace,path)
                data=load_workflow(path);errors=validate_workflow(data,workspace)
                result.append({"id":str(data.get("id","")),"name":str(data.get("name",path.stem)),"path":path.relative_to(workspace).as_posix(),"plugin":None,"ok":not errors,"errors":errors})
            except Exception as exc:result.append({"id":"INVALID","name":str(exc),"path":path.relative_to(workspace).as_posix(),"plugin":None,"ok":False,"errors":[f"Workflow parse error: {exc}"]})
    try:
        from .plugins import iter_active_plugins
        for pid,aver,snap,manifest,_ in iter_active_plugins(workspace):
            wf_dir=safe_path(snap,manifest["exports"]["workflows_dir"])
            if not wf_dir.exists():continue
            for path in sorted(list(wf_dir.rglob("*.yaml"))+list(wf_dir.rglob("*.yml"))):
                if is_platform_metadata(path):continue
                rel=f"{pid}:{path.relative_to(wf_dir).as_posix()}"
                try:
                    safe_path(snap,path)
                    data=load_workflow(path);errors=validate_workflow(data,workspace,plugin_id=pid)
                    result.append({"id":str(data.get("id","")),"name":str(data.get("name",path.stem)),"path":rel,"plugin":f"{pid}@{aver}","ok":not errors,"errors":errors})
                except Exception as exc:result.append({"id":"INVALID","name":str(exc),"path":rel,"plugin":f"{pid}@{aver}","ok":False,"errors":[f"Workflow parse error: {exc}"]})
    except Exception as exc:
        result.append({"id":"INVALID","name":str(exc),"path":"manifests/plugins-lock.json","plugin":None,"ok":False,"errors":[str(exc)]})
    return result
