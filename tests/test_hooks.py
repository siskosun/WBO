import json
import subprocess
import sys
from pathlib import Path

HOOK=Path(__file__).resolve().parents[1]/"templates"/"hooks"/"claude_pre_tool_use.py"

def _run(payload):
    return subprocess.run([sys.executable,str(HOOK)],input=json.dumps(payload),text=True,capture_output=True)

def test_blocks_human_approval_commands_and_python_bypass():
    direct=_run({"tool_name":"Bash","tool_input":{"command":"wbo run approve abc step --actor human"}})
    assert direct.returncode==2
    assert "human" in direct.stderr.lower()
    imported=_run({"tool_name":"PowerShell","tool_input":{"command":"python -c \"from wbo.runs import approve_step\""}})
    assert imported.returncode==2

def test_blocks_protected_writes_and_allows_unrelated_actions():
    protected=_run({"tool_name":"Edit","tool_input":{"file_path":r"C:\work\workspace\raw\source.md"}})
    assert protected.returncode==2
    registry=_run({"tool_name":"Write","tool_input":{"file_path":"manifests/source-registry.json"}})
    assert registry.returncode==2
    plugin_lock=_run({"tool_name":"Write","tool_input":{"file_path":"manifests/plugins-lock.json"}})
    assert plugin_lock.returncode==2
    plugin_policy=_run({"tool_name":"Edit","tool_input":{"file_path":"manifests/workspace-policy.yaml"}})
    assert plugin_policy.returncode==2
    plugin_snap=_run({"tool_name":"Write","tool_input":{"file_path":".wbo/plugins/ads/1.0.0/plugin.yaml"}})
    assert plugin_snap.returncode==2
    safe=_run({"tool_name":"Bash","tool_input":{"command":"wbo status"}})
    assert safe.returncode==0
