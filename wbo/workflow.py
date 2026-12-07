from pathlib import Path
import yaml
ALLOWED={"agent_task","user_approval","local_script","tool_call","output"}
def validate(data,workspace=None):
 errors=[]
 for k in ("id","name","version","description","steps"):
  if k not in data:errors.append("Missing required field: "+k)
 steps=data.get("steps")
 if not isinstance(steps,list) or not steps:return errors+["steps must be a non-empty list"]
 seen=set()
 for i,s in enumerate(steps,1):
  if not isinstance(s,dict):errors.append(f"Step {i} must be a mapping");continue
  sid=s.get("id");kind=s.get("type")
  if not isinstance(sid,str) or not sid:errors.append(f"Step {i} missing id")
  elif sid in seen:errors.append("Duplicate step id: "+sid)
  else:seen.add(sid)
  if kind not in ALLOWED:errors.append(f"Step {i} unsupported type: {kind}");continue
  required={"agent_task":"instruction","user_approval":"prompt","tool_call":"tool","local_script":"path","output":"path"}.get(kind)
  if not s.get(required):errors.append(f"Step {i} {kind} requires {required}")
  if kind in ("local_script","output") and workspace:
   p=(workspace/s["path"]).resolve()
   if not p.is_relative_to(workspace.resolve()):errors.append(f"Step {i} path escapes workspace")
   elif kind=="local_script" and not p.is_file():errors.append(f"Step {i} script missing")
 return errors
def load(path):
 data=yaml.safe_load(path.read_text(encoding="utf-8"))
 if not isinstance(data,dict):raise ValueError("Workflow must be a YAML mapping")
 return data
