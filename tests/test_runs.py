import builtins
import sys
import pytest
from wbo.workspace import init_workspace
from wbo.runs import start_run,record_step,finish_run,list_runs,approve_step,show_run

def _workflow(workspace):
    path=workspace/"workflows"/"sample.yaml"
    path.write_text("""id: sample
name: Sample
version: 1.0.0
description: Test workflow
inputs:
  - id: goal
    type: text
    required: true
  - id: request
    type: path
    required: true
steps:
  - id: draft
    type: agent_task
    instruction: Draft a result
  - id: approve
    type: user_approval
    prompt: Approve it
    risk_level: high
    impact: Changes a business-critical workflow
  - id: save
    type: output
    path: outputs/result.md
""",encoding="utf-8")
    return path

def test_run_lifecycle_and_persistent_events(tmp_path,monkeypatch,capsys):
    workspace=tmp_path/"workspace";init_workspace(workspace);definition=_workflow(workspace)
    request=workspace/"inbox/request.md";request.write_text("Original",encoding="utf-8")
    with pytest.raises(ValueError,match="Missing required"):start_run(workspace,"sample.yaml",{})
    started=start_run(workspace,"sample.yaml",{"goal":"draft","request":"inbox/request.md"});rid=started["run_id"]
    definition.write_text("broken: [",encoding="utf-8");request.write_text("Changed",encoding="utf-8")
    assert (workspace/started["inputs"]["request"]).read_text(encoding="utf-8")=="Original"
    with pytest.raises(ValueError):finish_run(workspace,rid,"completed")
    with pytest.raises(ValueError):record_step(workspace,rid,"approve","started")
    record_step(workspace,rid,"draft","started")
    with pytest.raises(ValueError):record_step(workspace,rid,"draft","completed",output_ref="AGENTS.md")
    record_step(workspace,rid,"draft","completed","Draft ready")
    record_step(workspace,rid,"approve","started")
    with pytest.raises(ValueError):record_step(workspace,rid,"approve","completed")
    with pytest.raises(ValueError):record_step(workspace,rid,"approve","skipped")
    monkeypatch.setattr(sys.stdin,"isatty",lambda:False)
    with pytest.raises(ValueError,match="interactive"):approve_step(workspace,rid,"approve","agent")
    monkeypatch.setattr(sys.stdin,"isatty",lambda:True)
    monkeypatch.setattr(builtins,"input",lambda:f"APPROVE {rid[:8]} approve")
    approve_step(workspace,rid,"approve","human")
    import json
    events=[json.loads(line) for line in (workspace/".wbo"/"runs.jsonl").read_text(encoding="utf-8").splitlines()]
    approval=next(event for event in events if event.get("event")=="approval_granted")
    assert approval["risk_level"]=="high"
    assert approval["impact"]=="Changes a business-critical workflow"
    assert "Type exactly" not in capsys.readouterr().out
    record_step(workspace,rid,"approve","failed")
    record_step(workspace,rid,"approve","started")
    with pytest.raises(ValueError,match="this attempt"):record_step(workspace,rid,"approve","completed")
    approve_step(workspace,rid,"approve","human")
    record_step(workspace,rid,"approve","completed")
    record_step(workspace,rid,"save","started")
    with pytest.raises(ValueError):record_step(workspace,rid,"save","completed")
    out=workspace/started["resolved_outputs"]["save"];out.parent.mkdir(parents=True);out.write_text("result",encoding="utf-8")
    record_step(workspace,rid,"save","completed")
    out.write_text("changed",encoding="utf-8")
    with pytest.raises(ValueError,match="changed"):finish_run(workspace,rid,"completed")
    out.write_text("result",encoding="utf-8")
    assert finish_run(workspace,rid,"completed")["status"]=="completed"
    assert show_run(workspace,rid)["status"]=="completed"
    assert list_runs(workspace)[0]["status"]=="completed"

def test_workflow_path_escape_rejected(tmp_path):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    from wbo.workflow import validate_workflow
    data={"id":"bad","name":"Bad","version":"1","description":"test","steps":[{"id":"invoke","type":"skill","name":"../../outside","task":"Try"},{"id":"save","type":"output","path":"wiki/concepts/changed.md"}]}
    errors=validate_workflow(data,workspace)
    assert any("out-of-workspace" in x for x in errors)
    assert any("under outputs/" in x for x in errors)

def test_snapshot_tampering_blocks_run(tmp_path):
    workspace=tmp_path/"workspace";init_workspace(workspace);_workflow(workspace)
    (workspace/"inbox/request.md").write_text("Original",encoding="utf-8")
    run=start_run(workspace,"sample.yaml",{"goal":"draft","request":"inbox/request.md"})
    (workspace/run["inputs"]["request"]).write_text("tampered",encoding="utf-8")
    with pytest.raises(ValueError,match="Input snapshot changed"):record_step(workspace,run["run_id"],"draft","started")

def test_cli_exact_commands(tmp_path,monkeypatch,capsys):
    import json
    from wbo.cli import main
    workspace=tmp_path/"workspace";init_workspace(workspace);_workflow(workspace)
    (workspace/"inbox/request.md").write_text("Original",encoding="utf-8")
    monkeypatch.setenv("WBO_WORKSPACE",str(workspace))
    assert main(["run","start","sample.yaml","-i","goal=draft","-i","request=inbox/request.md"])==0
    rid=json.loads(capsys.readouterr().out)["run_id"]
    assert main(["run","step",rid,"draft","--status","started"])==0
    capsys.readouterr()
    assert main(["run","step",rid,"draft","--status","completed"])==0
    capsys.readouterr()
    assert main(["run","resume",rid])==0
    assert json.loads(capsys.readouterr().out)["next_step"]=="approve"
    assert main(["run","finish",rid,"--status","cancelled"])==0

def test_run_anchor_reports_chain_tip(tmp_path):
    import json
    from wbo.runs import anchor_runs
    workspace=tmp_path/"workspace";init_workspace(workspace)
    empty=anchor_runs(workspace)
    assert empty["event_count"]==0
    assert empty["tip_sha256"]=="0"*64
    _workflow(workspace)
    request=workspace/"inbox"/"request.md";request.write_text("source",encoding="utf-8")
    start_run(workspace,"sample.yaml",{"goal":"draft","request":"inbox/request.md"})
    anchor=anchor_runs(workspace)
    events=[json.loads(line) for line in (workspace/".wbo"/"runs.jsonl").read_text(encoding="utf-8").splitlines()]
    assert anchor["event_count"]==1
    assert anchor["tip_sha256"]==events[-1]["event_sha256"]


def test_approval_risk_metadata_is_validated():
    from wbo.workflow import validate_workflow
    base={"id":"risk","name":"Risk","version":"1","description":"test","steps":[{"id":"approve","type":"user_approval","prompt":"Confirm","risk_level":"urgent","impact":"  "}]}
    errors=validate_workflow(base)
    assert any("risk_level" in error for error in errors)
    assert any("impact" in error for error in errors)
