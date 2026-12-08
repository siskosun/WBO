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


def test_finish_run_enforces_numeric_delivery_gate(tmp_path):
    import hashlib
    import yaml
    workspace=tmp_path/"workspace";init_workspace(workspace)
    source=workspace/"materials"/"spend.csv"
    source.write_text("channel,amount\ndouyin,12\n",encoding="utf-8")
    source_sha=hashlib.sha256(source.read_bytes()).hexdigest()
    wf=workspace/"workflows"/"report-gate.yaml"
    wf.write_text("""id: report-gate
name: Report Gate
version: 1.0.0
description: Require numeric validation before run completion
steps:
  - id: deliver
    type: output
    path: outputs/report.md
    require_numeric_check: true
""",encoding="utf-8")
    started=start_run(workspace,"report-gate.yaml")
    rid=started["run_id"]
    report_rel=started["resolved_outputs"]["deliver"]
    manifest_rel=started["resolved_numeric_manifests"]["deliver"]
    report_file=workspace/report_rel
    manifest_file=workspace/manifest_rel
    report_file.parent.mkdir(parents=True,exist_ok=True)

    record_step(workspace,rid,"deliver","started")
    report_file.write_text("# Report\n\nSpend: 13 元\n",encoding="utf-8")
    record_step(workspace,rid,"deliver","completed")

    # 1. Missing manifest blocks finish
    with pytest.raises(ValueError,match="Missing required numeric check manifest"):
        finish_run(workspace,rid,"completed")

    # 2. Manifest pointing to another report blocks finish
    other_report=workspace/"outputs"/"other.md"
    other_report.write_text("# Other\n\nSpend: 12 元\n",encoding="utf-8")
    manifest_data={
        "schema_version":1,
        "report":{"path":"outputs/other.md"},
        "sources":{"spend":{"path":"materials/spend.csv","sha256":source_sha}},
        "checks":[{
            "id":"spend_total",
            "target":{"anchor":"Spend: "},
            "unit":"元",
            "inputs":{"val":{"source":"spend","column":"amount","filters":{"channel":"douyin"},"aggregation":"sum","expected_rows":1}},
            "formula":"val",
            "decimals":0,
        }],
    }
    manifest_file.write_text(yaml.safe_dump(manifest_data,allow_unicode=True,sort_keys=False),encoding="utf-8")
    with pytest.raises(ValueError,match="does not match expected deliverable"):
        finish_run(workspace,rid,"completed")

    # 3. Value mismatch (source=12, report=13) blocks finish
    manifest_data["report"]["path"]=report_rel
    manifest_file.write_text(yaml.safe_dump(manifest_data,allow_unicode=True,sort_keys=False),encoding="utf-8")
    with pytest.raises(ValueError,match="Value mismatch"):
        finish_run(workspace,rid,"completed")

    # 4. Modifying report after step completion without re-recording blocks finish
    report_file.write_text("# Report\n\nSpend: 12 元\n",encoding="utf-8")
    with pytest.raises(ValueError,match="changed"):
        finish_run(workspace,rid,"completed")

    # 5. Clean rerun with unpinned source blocks finish, then pinned source passes and binds receipt
    started2=start_run(workspace,"report-gate.yaml")
    rid2=started2["run_id"]
    rep2_rel=started2["resolved_outputs"]["deliver"]
    man2_rel=started2["resolved_numeric_manifests"]["deliver"]
    rep2=workspace/rep2_rel;rep2.parent.mkdir(parents=True,exist_ok=True)
    rep2.write_text("# Report\n\nSpend: 12 元\n",encoding="utf-8")
    record_step(workspace,rid2,"deliver","started")
    record_step(workspace,rid2,"deliver","completed")

    manifest_data["report"]["path"]=rep2_rel
    manifest_data["sources"]["spend"].pop("sha256")
    (workspace/man2_rel).write_text(yaml.safe_dump(manifest_data,allow_unicode=True,sort_keys=False),encoding="utf-8")
    with pytest.raises(ValueError,match="version-pinned"):
        finish_run(workspace,rid2,"completed")

    manifest_data["sources"]["spend"]["sha256"]=source_sha
    (workspace/man2_rel).write_text(yaml.safe_dump(manifest_data,allow_unicode=True,sort_keys=False),encoding="utf-8")
    done=finish_run(workspace,rid2,"completed")
    assert done["status"]=="completed"
    receipt=done["numeric_verifications"]["deliver"]
    assert receipt["report_path"]==rep2_rel
    assert receipt["report_sha256"]==hashlib.sha256(rep2.read_bytes()).hexdigest()
    assert receipt["manifest_sha256"]==hashlib.sha256((workspace/man2_rel).read_bytes()).hexdigest()
    assert receipt["sources"]["spend"]["sha256"]==source_sha
    assert (workspace/receipt["manifest_snapshot_path"]).is_file()
