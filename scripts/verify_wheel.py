from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path


def main(wheel_directory):
    wheel_dir = Path(wheel_directory).resolve()
    wheels = sorted(wheel_dir.glob("wanba_business_os-*.whl"))
    if len(wheels) != 1:
        raise SystemExit(f"Expected one wanba_business_os wheel in {wheel_dir}; found {len(wheels)}")
    wheel = wheels[0]
    required = [
        "wbo/upstream.json",
        "wbo/_resources/skills/material-ingest/SKILL.md",
        "wbo/_resources/skills/material-ingest/scripts/register_feishu.py",
        "wbo/_resources/skills/report-numeric-validation/SKILL.md",
        "wbo/_resources/skills/plugin-authoring/SKILL.md",
        "wbo/_resources/templates/AGENTS.md",
        "wbo/_resources/templates/agent-permissions.md",
        "wbo/_resources/templates/report-numeric-check.yaml",
        "wbo/_resources/templates/data-quality-check.yaml",
        "wbo/_resources/templates/report-evidence.yaml",
        "wbo/_resources/templates/query-receipt.yaml",
        "wbo/_resources/templates/media-buying-report.md",
        "wbo/_resources/examples/media-buying-quality-workflow.yaml",
        "wbo/_resources/templates/workspace-policy.yaml",
        "wbo/_resources/templates/plugins/plugin.yaml",
        "wbo/_resources/templates/plugins/metrics.yaml",
        "wbo/_resources/templates/obsidian/app.json",
        "wbo/_resources/templates/hooks/claude_pre_tool_use.py",
        "wbo/_resources/templates/hooks/claude_continuity.py",
        "wbo/_resources/templates/hooks/claude-continuity-settings.example.json",
        "wbo/_resources/templates/continuity/agent-guide.md",
        "wbo/_resources/templates/continuity/README.md",
        "wbo/_resources/templates/continuity/workbuddy.md",
        "wbo/continuity_workbuddy.py",
        "wbo/continuity_views.py",
        "wbo/continuity_anchors.py",
        "wbo/continuity_language.py",
        "wbo/continuity_targets.py",
        "wbo/continuity_store.py",
        "wbo/continuity_cli.py",
        "wbo/_resources/examples/campaign-planning-workflow.yaml",
        "wbo/_resources/vendor/knowledge-compiler/scripts/vault_lint.py",
        "wbo/_resources/vendor/knowledge-compiler/scripts/vault_query.py",
        "wbo/_resources/vendor/knowledge-compiler/scripts/okf.py",
        "wbo/_resources/vendor/knowledge-compiler/LICENSE",
    ]
    plugin_root = "wbo/_resources/examples/plugins/organizational-learning/"
    required.extend(plugin_root + name for name in (
        "plugin.yaml", "README.md", "metrics/README.md", "templates/README.md",
        ".gitattributes", ".gitignore",
        "skills/context-prepare/SKILL.md", "skills/context-prepare/references/context-brief.md",
        "skills/decision-challenge/SKILL.md", "skills/decision-challenge/references/decision-review.md",
        "skills/learning-distill/SKILL.md", "skills/learning-distill/references/candidate-record.md",
        "skills/learning-distill/references/rule-promotion.md", "skills/learning-distill/references/replay-case.md",
        "skills/learning-distill/references/replay-examples.md",
        "workflows/learning-cycle.yaml", "workflows/learning-cycle-report.yaml",
    ))
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
        missing = [name for name in required if name not in names]
        if missing:
            raise SystemExit("Wheel is missing required resources: " + ", ".join(missing))

    with tempfile.TemporaryDirectory(prefix="wbo-whl-") as temp:
        root = Path(temp)
        target = root / "site"
        target.mkdir()
        offline_env = os.environ.copy()
        offline_env["PIP_NO_INDEX"] = "1"
        offline_env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
        dep_wheels = [p for p in wheel_dir.glob("*.whl") if p != wheel]
        install_cmd = [sys.executable, "-m", "pip", "install", "--no-index"]
        if dep_wheels:
            install_cmd.extend(["--find-links", str(wheel_dir)])
        else:
            install_cmd.append("--no-deps")
        install_cmd.extend(["--target", str(target), str(wheel)])
        # True offline wheel installation (--no-index) proves zero network access is required to unpack & run WBO.
        subprocess.run(install_cmd, env=offline_env, check=True)

        # Preserve host site-packages for PyYAML while forcing WBO itself to load from the offline wheel install dir.
        existing_py = os.environ.get("PYTHONPATH", "")
        env = os.environ.copy()
        env["PYTHONPATH"] = str(target) + (os.pathsep + existing_py if existing_py else "")

        workspace = root / "ws"
        subprocess.run([sys.executable, "-m", "wbo", "init", str(workspace)], cwd=root, env=env, check=True)
        assert (workspace / "AGENTS.md").is_file()
        assert (workspace / "skills" / "material-ingest" / "SKILL.md").is_file()
        feishu_helper = workspace / "skills" / "material-ingest" / "scripts" / "register_feishu.py"
        assert feishu_helper.is_file()
        subprocess.run([sys.executable, str(feishu_helper), "--help"], cwd=root, env=env, check=True)
        assert (workspace / "skills" / "report-numeric-validation" / "SKILL.md").is_file()
        assert (workspace / "skills" / "plugin-authoring" / "SKILL.md").is_file()
        assert (workspace / "templates" / "plugins" / "plugin.yaml").is_file()
        assert (workspace / "templates" / "plugins" / "metrics.yaml").is_file()
        assert (workspace / "templates" / "workspace-policy.yaml").is_file()
        assert (workspace / "templates" / "continuity" / "README.md").is_file()
        assert (workspace / "templates" / "continuity" / "agent-guide.md").is_file()
        assert (workspace / "templates" / "continuity" / "workbuddy.md").is_file()
        assert (workspace / "workflows" / "campaign-planning-workflow.yaml").is_file()
        for name in ("data-quality-check.yaml", "report-evidence.yaml", "query-receipt.yaml", "media-buying-report.md"):
            assert (workspace / "templates" / name).is_file()
        assert (workspace / "workflows" / "media-buying-quality-workflow.yaml").is_file()
        guide = subprocess.run(
            [sys.executable, "-m", "wbo", "guide", "-w", str(workspace)],
            cwd=root,
            env=env,
            check=True,
            capture_output=True,
        ).stdout.decode("utf-8")
        assert "campaign-planning-workflow.yaml" in guide
        assert "templates/report-numeric-check.yaml" in guide
        assert "AGENTS.md" in guide
        subprocess.run([sys.executable, "-m", "wbo", "query", "workspace", "-w", str(workspace)], cwd=root, env=env, check=True)

        # Verify the bundled reference plugin, not just a generated scaffold.
        import shutil
        reference_plugin = root / "organizational-learning"
        shutil.copytree(target / "wbo/_resources/examples/plugins/organizational-learning", reference_plugin)
        for args in (
            ("plugin", "install", str(reference_plugin)),
            ("plugin", "check"),
            ("metrics", "validate"),
            ("workflows", "validate"),
            ("validate",),
        ):
            subprocess.run([sys.executable, "-m", "wbo", *args, "-w", str(workspace)], cwd=root, env=env, check=True)
        export_dest = root / "client-skills"
        subprocess.run([sys.executable, "-m", "wbo", "skills", "export", str(export_dest),
                        "--include-plugins", "--apply", "-w", str(workspace)], cwd=root, env=env, check=True)
        assert (export_dest / "wbo-organizational-learning-context-prepare/references/context-brief.md").is_file()
        assert (export_dest / "wbo-organizational-learning-decision-challenge/references/decision-review.md").is_file()
        assert (export_dest / "wbo-organizational-learning-learning-distill/references/replay-examples.md").is_file()

        # Verify zero-edit wbo plugin init scaffolding -> install -> workflow/metric validation
        scaffolded = root / "lucky-plugin"
        subprocess.run([sys.executable, "-m", "wbo", "plugin", "init", str(scaffolded), "--id", "lucky"], cwd=root, env=env, check=True)
        subprocess.run([sys.executable, "-m", "wbo", "plugin", "install", str(scaffolded), "-w", str(workspace)], cwd=root, env=env, check=True)
        subprocess.run([sys.executable, "-m", "wbo", "workflows", "validate", "-w", str(workspace)], cwd=root, env=env, check=True)

        # Verify declarative plugin installation and authoritative metric contract from offline wheel
        plugin_src = root / "ads-plugin"
        (plugin_src / "metrics").mkdir(parents=True)
        (plugin_src / "plugin.yaml").write_text(
            'schema_version: 1\nid: ads\nname: "Ads"\nversion: "1.0.0"\nlayer: department\nmin_wbo_version: "0.5.0"\n',
            encoding="utf-8",
        )
        (plugin_src / "metrics" / "ads.yaml").write_text(
            'schema_version: 1\nmetrics:\n  - id: ads.spend_yuan\n    title: "Spend"\n    unit: "元"\n'
            '    approved_formula: "spend"\n    inputs:\n      spend:\n        allowed_aggregations: ["sum"]\n',
            encoding="utf-8",
        )
        subprocess.run([sys.executable, "-m", "wbo", "plugin", "install", str(plugin_src), "-w", str(workspace)], cwd=root, env=env, check=True)
        subprocess.run([sys.executable, "-m", "wbo", "plugin", "check", "-w", str(workspace)], cwd=root, env=env, check=True)
        subprocess.run([sys.executable, "-m", "wbo", "metrics", "show", "ads.spend_yuan", "-w", str(workspace)], cwd=root, env=env, check=True)

        # Verify numeric report check from offline wheel
        src_csv = workspace / "materials" / "spend.csv"
        src_csv.write_text("channel,spend\ndouyin,100\n", encoding="utf-8")
        src_sha = hashlib.sha256(src_csv.read_bytes()).hexdigest()
        rep_md = workspace / "outputs" / "report.md"
        rep_md.write_text("# Report\n\nSpend: 100 元\n", encoding="utf-8")
        man_yaml = workspace / "report-checks" / "report.numeric.yaml"
        man_yaml.write_text(
            f'schema_version: 1\nrequire_metrics: true\nreport:\n  path: outputs/report.md\n'
            f'sources:\n  s:\n    path: materials/spend.csv\n    sha256: "{src_sha}"\n'
            f'checks:\n  - id: c1\n    metric_id: ads.spend_yuan\n    target:\n      anchor: "Spend: "\n'
            f'    unit: "元"\n    decimals: 0\n    inputs:\n      spend:\n        source: s\n'
            f'        column: spend\n        filters:\n          channel: douyin\n        aggregation: sum\n',
            encoding="utf-8",
        )
        subprocess.run([sys.executable, "-m", "wbo", "report", "validate", "report-checks/report.numeric.yaml", "--require-pinned", "-w", str(workspace)], cwd=root, env=env, check=True)
        subprocess.run([sys.executable, "-m", "wbo", "validate", "-w", str(workspace)], cwd=root, env=env, check=True)
        subprocess.run([sys.executable, "-m", "wbo", "lint", "--strict", "-w", str(workspace)], cwd=root, env=env, check=True)


        # Exercise joined gates from the installed wheel with synthetic files only.
        def call_wbo(*args):
            command = [sys.executable, "-m", "wbo", *args, "-w", str(workspace)]
            completed = subprocess.run(command, cwd=root, env=env, capture_output=True, encoding="utf-8")
            if completed.returncode:
                raise RuntimeError(f"Wheel smoke failed: {command}: {completed.stdout}\n{completed.stderr}")
            return json.loads(completed.stdout)

        for action in ("brief", "history", "calculate", "target-check", "threshold-check"):
            subprocess.run([sys.executable, "-m", "wbo", "continuity", action, "--help"],
                           cwd=root, env=env, check=True, capture_output=True)
        ledger = call_wbo("continuity", "start", "--task", "wheel", "--session-id", "wheel")
        lid = ledger["result"]["ledger_id"]
        for action in ("brief", "history"):
            assert call_wbo("continuity", action, "--ledger-id", lid)["ok"]

        def write_manifest(relative, obj):
            target = workspace / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")

        sample = root / "synthetic.csv"
        sample.write_text("channel,spend\nexample,100\n", encoding="utf-8")
        registered = call_wbo("ingest", str(sample))
        source = {"source_id": registered["source_id"], "version": registered["source_sha256"]}
        sql = workspace / "materials/synthetic.sql"
        sql.write_text("SELECT 100 AS spend;", encoding="utf-8")
        run = call_wbo("run", "start", "media-buying-quality-workflow.yaml")
        run_id = run["run_id"]
        report = run["resolved_outputs"]["deliver_report"]
        numeric = run["resolved_numeric_manifests"]["deliver_report"]
        quality = run["resolved_data_quality_manifests"]["deliver_report"]
        evidence = run["resolved_evidence_manifests"]["deliver_report"]
        receipt = f"outputs/runs/{run_id}/query.receipt.yaml"
        call_wbo("run", "step", run_id, "deliver_report", "--status", "started")
        (workspace / report).parent.mkdir(parents=True, exist_ok=True)
        (workspace / report).write_text("Spend: 100 yuan\n\nExample conclusion.\n", encoding="utf-8")
        write_manifest(receipt, {"schema_version": 1, "query": {"sql_path": "materials/synthetic.sql",
            "sql_sha256": hashlib.sha256(sql.read_bytes()).hexdigest(), "job_id": "synthetic"},
            "result": source})
        write_manifest(quality, {"schema_version": 1, "sources": {"s": {**source, "query_receipt": receipt}},
            "checks": [{"id": "rows", "source": "s", "type": "row_count", "min": 1}]})
        write_manifest(numeric, {"schema_version": 1, "report": {"path": report}, "sources": {"s": source},
            "checks": [{"id": "spend", "target": {"anchor": "Spend: "}, "unit": "yuan",
                        "decimals": 0, "formula": "v", "inputs": {"v": {
                            "source": "s", "column": "spend", "aggregation": "sum"}}}]})
        write_manifest(evidence, {"schema_version": 1, "report": {"path": report}, "numeric_manifest": numeric,
            "claims": [{"id": "conclusion", "statement": "Example conclusion.",
                        "target": {"block_text": "Example conclusion."},
                        "evidence": [{"type": "numeric_check", "check_id": "spend"}]}]})
        assert call_wbo("data", "receipt", receipt, "--require-pin")["ok"]
        assert call_wbo("data", "validate", quality, "--require-query-receipts")["ok"]
        assert call_wbo("report", "evidence-validate", evidence)["ok"]
        call_wbo("run", "step", run_id, "deliver_report", "--status", "completed")
        finished = call_wbo("run", "finish", run_id, "--status", "completed")
        assert finished["delivery_verifications"]["deliver_report"]["data_quality"]["ok"]
        assert finished["delivery_verifications"]["deliver_report"]["evidence"]["ok"]
        assert call_wbo("validate")["ok"]


if __name__ == "__main__":
    main(sys.argv[1])
