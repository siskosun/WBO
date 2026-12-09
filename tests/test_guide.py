import os
import json
from pathlib import Path
import subprocess
import sys

import yaml

from wbo.cli import main
from wbo.guide import render_guide
from wbo.plugins import init_plugin, install_plugin, set_plugin_enabled
from wbo.workflow import list_workflows
from wbo.workspace import init_workspace


def _snapshot(root):
    return {
        p.relative_to(root).as_posix(): p.read_bytes() if p.is_file() else None
        for p in root.rglob("*")
    }


def test_guide_discovers_live_assets_without_writing_or_displaying_content(tmp_path):
    workspace = tmp_path / "workspace"
    init_workspace(workspace)
    (workspace / "templates" / "monthly-check.md").write_text("PRIVATE_TEMPLATE_BODY", encoding="utf-8")
    (workspace / "inbox" / "private-source.txt").write_text("PRIVATE_SOURCE_BODY", encoding="utf-8")
    (workspace / "AGENTS.md").write_text("PRIVATE_WORKSPACE_RULE", encoding="utf-8")
    (workspace / "workflows" / "broken.yaml").write_text("bad: [PRIVATE_WORKFLOW_TEXT", encoding="utf-8")

    before = _snapshot(workspace)
    guide = render_guide(workspace)

    assert _snapshot(workspace) == before
    assert "templates/monthly-check.md" in guide
    assert "templates/report-numeric-check.yaml" in guide
    usable, blocked = guide.split("### 待复核工作流", 1)
    assert "broken.yaml" not in usable
    assert "broken.yaml" in blocked
    for item in list_workflows(workspace):
        if item["ok"]:
            assert item["path"].removeprefix("workflows/") in usable
    assert "AGENTS.md" in guide
    assert "private-source.txt" not in guide
    assert "PRIVATE_" not in guide


def test_guide_reflects_plugin_activation_and_authoritative_metrics(tmp_path):
    workspace = tmp_path / "workspace"
    init_workspace(workspace)
    plugin = tmp_path / "department"
    init_plugin(plugin, "guide-ops")
    (plugin / "templates" / "enabled-only.md").write_text("PLUGIN_TEMPLATE_BODY", encoding="utf-8")
    install_plugin(workspace, plugin)
    plugin_workflows = [record["path"] for record in list_workflows(workspace) if record["plugin"] and record["ok"]]
    assert plugin_workflows

    guide = render_guide(workspace)
    assert "enabled-only.md" in guide
    assert "guide-ops@" in guide
    assert "### 权威指标" in guide
    for ref in plugin_workflows:
        assert ref in guide

    set_plugin_enabled(workspace, "guide-ops", enabled=False)
    guide = render_guide(workspace)
    assert "enabled-only.md" not in guide
    assert "guide-ops@" not in guide
    assert "### 权威指标" not in guide
    for ref in plugin_workflows:
        assert ref not in guide


def test_guide_shows_effective_rules_and_blocks_unready_workflows(tmp_path):
    workspace = tmp_path / "workspace"
    init_workspace(workspace)
    rules = workspace / "rules"
    rules.mkdir()
    (rules / "local-checks.md").write_text("Workspace-specific rule text", encoding="utf-8")

    policy = {
        "schema_version": 1,
        "required_plugins": [{"id": "required-baseline"}],
        "require_authoritative_metrics_for_outputs": True,
    }
    (workspace / "manifests" / "workspace-policy.yaml").write_text(yaml.safe_dump(policy), encoding="utf-8")
    guide = render_guide(workspace)
    available, blocked = guide.split("### 待复核工作流", 1)
    assert "工作区预检未通过" in available
    assert "campaign-planning-workflow.yaml" not in available
    assert "campaign-planning-workflow.yaml" in blocked
    assert "manifests/workspace-policy.yaml" in guide
    assert "rules/local-checks.md" in guide
    assert "required-baseline" in guide
    assert "报告输出必须通过数值验收" in guide
    assert "报告验收必须绑定权威指标" in guide


def test_guide_marks_missing_plugin_tools(tmp_path):
    workspace = tmp_path / "workspace"
    init_workspace(workspace)
    plugin = tmp_path / "department"
    init_plugin(plugin, "guide-ops")
    manifest = plugin / "plugin.yaml"
    data = yaml.safe_load(manifest.read_text(encoding="utf-8"))
    data["requires_tools"] = ["wbo-missing-guide-fixture-tool"]
    manifest.write_text(yaml.safe_dump(data), encoding="utf-8")
    install_plugin(workspace, plugin)

    guide = render_guide(workspace)
    ready, blocked = guide.split("### 待复核工作流", 1)
    assert "wbo-missing-guide-fixture-tool" in ready
    assert "guide-ops:" not in ready
    assert "guide-ops:" in blocked
    assert "缺少声明的工具" in blocked


def test_guide_unconfigured_and_explicit_workspace_selection(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("WBO_WORKSPACE", raising=False)
    assert main(["guide"]) == 0
    assert "wbo init <工作区>" in capsys.readouterr().out
    assert not (tmp_path / ".wbo").exists()

    workspace = tmp_path / "workspace"
    init_workspace(workspace)
    monkeypatch.setenv("WBO_WORKSPACE", str(workspace))
    assert main(["guide"]) == 0
    assert workspace.as_posix() in capsys.readouterr().out

    assert main(["guide", "-w", str(tmp_path / "typo")]) == 2
    assert "Not a WBO workspace" in capsys.readouterr().err
    monkeypatch.delenv("WBO_WORKSPACE")
    monkeypatch.chdir(workspace)
    assert main(["guide"]) == 0
    assert "可用工作流" in capsys.readouterr().out


def test_native_guide_is_utf8_under_a_different_code_page(tmp_path):
    workspace = tmp_path / "workspace"
    init_workspace(workspace)
    process = subprocess.run(
        [sys.executable, "-B", "-m", "wbo", "guide", "-w", str(workspace)],
        cwd=Path(__file__).resolve().parents[1],
        env={**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"},
        capture_output=True,
        timeout=20,
    )
    assert process.returncode == 0, process.stderr
    guide = process.stdout.decode("utf-8")
    assert guide.startswith("# WBO 使用指南\n")
    assert "## 可用模板" in guide


def test_native_json_commands_are_utf8_under_a_different_code_page(tmp_path):
    source_root = Path(__file__).resolve().parents[1]
    environment = {**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"}
    workspace = tmp_path / "研究工作区"
    process = subprocess.run(
        [sys.executable, "-B", "-m", "wbo", "init", str(workspace), "--name", "运营资料"],
        cwd=source_root,
        env=environment,
        capture_output=True,
        timeout=20,
    )
    assert process.returncode == 0, process.stderr.decode("utf-8", errors="replace")
    receipt = json.loads(process.stdout.decode("utf-8"))
    assert receipt["workspace"] == str(workspace.resolve())
    assert (workspace / ".wbo" / "config.json").is_file()

    plugin = tmp_path / "部门插件"
    process = subprocess.run(
        [
            sys.executable, "-B", "-m", "wbo", "plugin", "init", str(plugin),
            "--id", "ops-guide", "--name", "运营插件",
        ],
        cwd=source_root,
        env=environment,
        capture_output=True,
        timeout=20,
    )
    assert process.returncode == 0, process.stderr.decode("utf-8", errors="replace")
    assert json.loads(process.stdout.decode("utf-8"))["name"] == "运营插件"
    assert (plugin / "plugin.yaml").is_file()


def test_guide_lists_local_feishu_and_delivery_entry_points(tmp_path):
    workspace = tmp_path / "workspace"
    init_workspace(workspace)
    guide = render_guide(workspace)

    assert "wbo ingest <本地文件> -w <工作区>" in guide
    assert 'python "<工作区>/skills/material-ingest/scripts/register_feishu.py"' in guide
    assert '--doc "<飞书链接>" -w "<工作区>"' in guide
    assert "用户已授权的 `lark-cli`" in guide
    assert "wbo data receipt <回执清单> --require-pin" in guide
    assert "wbo data validate <质量清单>" in guide
    assert "wbo report evidence-validate <证据清单>" in guide


def test_guide_moves_a_workflow_to_available_when_its_required_metric_is_registered(tmp_path):
    workspace = tmp_path / "workspace"
    init_workspace(workspace)
    definition = {
        "id": "metric-check",
        "name": "Metric check",
        "version": "1",
        "description": "Require a workspace metric before delivery.",
        "steps": [
            {
                "id": "report",
                "type": "output",
                "path": "outputs/check.md",
                "require_numeric_check": True,
                "required_metric_ids": ["guide.total"],
            },
        ],
    }
    (workspace / "workflows" / "metric-check.yaml").write_text(yaml.safe_dump(definition), encoding="utf-8")
    guide = render_guide(workspace)
    ready, blocked = guide.split("### 待复核工作流", 1)
    assert "metric-check.yaml" not in ready
    assert "metric-check.yaml" in blocked
    assert "缺少必验指标 `guide.total`" in blocked

    metrics = workspace / "metrics"
    metrics.mkdir()
    metric = {
        "id": "guide.total", "title": "Guide total", "unit": "元", "approved_formula": "amount",
        "inputs": {"amount": {"allowed_aggregations": ["sum"]}},
    }
    (metrics / "local.yaml").write_text(yaml.safe_dump({"schema_version": 1, "metrics": [metric]}), encoding="utf-8")
    guide = render_guide(workspace)
    assert "metric-check.yaml" in guide.split("## 可用模板", 1)[0]
    assert "缺少必验指标" not in guide


def test_guide_uses_snapshot_exports_instead_of_cached_export_paths(tmp_path):
    import json

    from wbo.plugins import load_lock, lock_path

    workspace = tmp_path / "workspace"
    init_workspace(workspace)
    plugin = tmp_path / "department"
    init_plugin(plugin, "guide-ops")
    (plugin / "templates" / "real-plugin-template.md").write_text("Owned template", encoding="utf-8")
    install_plugin(workspace, plugin)
    (workspace / "inbox" / "unrelated-file.txt").write_text("Unrelated source", encoding="utf-8")

    lock = load_lock(workspace)
    record = lock["plugins"]["guide-ops"]
    exports = record["versions"][record["active_version"]]["manifest"]["exports"]
    exports["templates_dir"] = str(workspace / "inbox")
    exports["metrics_dir"] = str(workspace / "inbox")
    lock_path(workspace).write_text(json.dumps(lock), encoding="utf-8")

    guide = render_guide(workspace)
    assert "real-plugin-template.md" in guide
    assert "unrelated-file.txt" not in guide
    assert "工作区预检未通过" in guide
    assert "### 权威指标" not in guide
