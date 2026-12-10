from pathlib import Path

import yaml

from wbo.plugins import install_plugin, validate_active_plugin_set
from wbo.runs import start_run
from wbo.search import search_workspace
from wbo.validate import validate_workspace
from wbo.workspace import init_workspace


def test_organizational_learning_plugin_installs_and_validates(tmp_path):
    repo_root = Path(__file__).resolve().parents[1]
    plugin_dir = repo_root / "examples" / "plugins" / "organizational-learning"
    workspace = tmp_path / "workspace"
    init_workspace(workspace)

    installed = install_plugin(workspace, plugin_dir)
    assert installed["id"] == "organizational-learning"
    assert installed["active_version"] == "0.1.0"
    assert validate_active_plugin_set(workspace)["ok"]
    assert validate_workspace(workspace)["ok"]

    from wbo.cli import main

    assert main(["plugin", "check", "-w", str(workspace)]) == 0
    assert main(["workflows", "validate", "-w", str(workspace)]) == 0

    hits = search_workspace(workspace, "historical business context prior decisions")
    assert any(
        item["path"].startswith("plugin:organizational-learning/")
        and "context-prepare" in item["path"]
        for item in hits
    )

    started = start_run(
        workspace,
        "organizational-learning:learning-cycle.yaml",
        {"task_brief": "Analyze a material change in user retention and its business implications."},
    )
    assert started["workflow_plugin"] == "organizational-learning"
    snapshot = yaml.safe_load((workspace / started["snapshot_path"]).read_text(encoding="utf-8"))
    step_ids = [step["id"] for step in snapshot["steps"]]
    assert step_ids == [
        "prepare_context",
        "execute_task",
        "challenge_decision",
        "human_review",
        "finalize_output",
        "distill_learning",
    ]
    approval = next(step for step in snapshot["steps"] if step["id"] == "human_review")
    assert approval["type"] == "user_approval"
    assert approval["risk_level"] == "high"
