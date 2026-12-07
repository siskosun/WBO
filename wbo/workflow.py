from pathlib import Path
import yaml
ALLOWED={"skill","agent_task","user_approval","local_script","tool_call","output"}
def load_workflow(path:Path):
    data=yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data,dict):raise ValueError("Workflow must be a YAML mapping")
    return data
def validate_workflow(data,workspace=None):
    errors=[]
    for key in ("id","name","version","description","steps"):
        if key not in data:errors.append(f"Missing required field: {key}")
    steps=data.get("steps")
    if not isinstance(steps,list) or not steps:return errors+["steps must be a non-empty list"]
    seen=set()
    for i,step in enumerate(steps,1):
        if not isinstance(step,dict):errors.append(f"Step {i} must be a mapping");continue
        sid=step.get("id");kind=step.get("type")
        if not isinstance(sid,str) or not sid.strip():errors.append(f"Step {i} missing id")
        elif sid in seen:errors.append(f"Duplicate step id: {sid}")
        else:seen.add(sid)
        if not isinstance(kind,str) or kind not in ALLOWED:errors.append(f"Step {i} unsupported type: {kind}");continue
        required={"skill":("name","task"),"agent_task":("instruction",),"user_approval":("prompt",),"local_script":("path",),"tool_call":("tool",),"output":("path",)}[kind]
        for field in required:
            if not step.get(field):errors.append(f"Step {i} {kind} requires {field}")
        if kind=="skill" and workspace is not None and step.get("name"):
            skills_root=(workspace/"skills").resolve();skill_path=(skills_root/str(step["name"])/"SKILL.md").resolve()
            if not skill_path.is_relative_to(skills_root) or not skill_path.is_file():errors.append(f"Step {i} references missing or out-of-workspace Skill: {step.get('name')}")
        if kind in {"local_script","output"} and workspace is not None and step.get("path"):
            if not isinstance(step["path"],str):errors.append(f"Step {i} path must be a string");continue
            candidate=(workspace/step["path"]).resolve()
            if not candidate.is_relative_to(workspace.resolve()):errors.append(f"Step {i} path escapes workspace")
            elif kind=="local_script" and not candidate.is_file():errors.append(f"Step {i} script does not exist: {step['path']}")
    return errors
def list_workflows(workspace):
    result=[];root=workspace/"workflows"
    for path in sorted(list(root.rglob("*.yaml"))+list(root.rglob("*.yml"))):
        try:
            data=load_workflow(path);errors=validate_workflow(data,workspace)
            result.append({"id":str(data.get("id","")),"name":str(data.get("name",path.stem)),"path":path.relative_to(workspace).as_posix(),"ok":not errors,"errors":errors})
        except Exception as exc:result.append({"id":"INVALID","name":str(exc),"path":path.relative_to(workspace).as_posix(),"ok":False})
    return result
