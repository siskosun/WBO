from __future__ import annotations

import hashlib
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
        "wbo/_resources/templates/workspace-policy.yaml",
        "wbo/_resources/templates/plugins/plugin.yaml",
        "wbo/_resources/templates/plugins/metrics.yaml",
        "wbo/_resources/templates/obsidian/app.json",
        "wbo/_resources/templates/hooks/claude_pre_tool_use.py",
        "wbo/_resources/examples/campaign-planning-workflow.yaml",
        "wbo/_resources/vendor/knowledge-compiler/scripts/vault_lint.py",
        "wbo/_resources/vendor/knowledge-compiler/scripts/vault_query.py",
        "wbo/_resources/vendor/knowledge-compiler/scripts/okf.py",
        "wbo/_resources/vendor/knowledge-compiler/LICENSE",
    ]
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
        assert (workspace / "workflows" / "campaign-planning-workflow.yaml").is_file()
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


if __name__ == "__main__":
    main(sys.argv[1])
