from pathlib import Path
import pytest
from wbo.workspace import init_workspace
from wbo.runs import start_run,record_step,finish_run,list_runs

def _workflow(workspace):
    path=workspace/"workflows"/"sample.yaml"
    path.write_text("""id: sample
name: Sample
version: 1.0.0
description: Test workflow
steps:
  - id: draft
    type: agent_task
    instruction: Draft a result
  - id: approve
    type: user_approval
    prompt: Approve it
""",encoding="utf-8")
    return path

def test_run_lifecycle_and_persistent_events(tmp_path):
    workspace=tmp_path/"workspace";init_workspace(workspace);_workflow(workspace)
    started=start_run(workspace,"sample.yaml",["inbox/request.md"]);rid=started["run_id"]
    with pytest.raises(ValueError):finish_run(workspace,rid,"completed")
    with pytest.raises(ValueError):record_step(workspace,rid,"approve","started")
    record_step(workspace,rid,"draft","started")
    record_step(workspace,rid,"draft","completed","Draft ready","outputs/draft.md")
    record_step(workspace,rid,"approve","started")
    with pytest.raises(ValueError):record_step(workspace,rid,"approve","completed")
    with pytest.raises(ValueError):record_step(workspace,rid,"approve","skipped")
    record_step(workspace,rid,"approve","completed","User approved","",approval_confirmed=True)
    finished=finish_run(workspace,rid,"completed","Workflow finished")
    assert finished["status"]=="completed"
    assert list_runs(workspace)[0]["status"]=="completed"
    with pytest.raises(ValueError):record_step(workspace,rid,"draft","completed")

def test_workflow_path_escape_rejected(tmp_path):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    outside=workspace.parent/"outside";outside.mkdir();(outside/"SKILL.md").write_text("---\nname: outside\ndescription: test\n---")
    path=workspace/"workflows"/"bad.yaml"
    path.write_text("""id: bad
name: Bad
version: 1
description: Bad
steps:
  - id: invoke
    type: skill
    name: ../../outside
    task: Try to escape the workspace
""",encoding="utf-8")
    from wbo.workflow import load_workflow,validate_workflow
    assert any("out-of-workspace" in x for x in validate_workflow(load_workflow(path),workspace))
