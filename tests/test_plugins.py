import pytest
import yaml

from wbo.cli import main
from wbo.ingest import ingest_source
from wbo.plugins import (
    install_plugin,
    pin_plugin_version,
    set_plugin_enabled,
    validate_active_plugin_set,
)
from wbo.runs import finish_run, record_step, show_run, start_run
from wbo.search import search_workspace
from wbo.validate import validate_workspace
from wbo.workspace import init_workspace


def _make_plugin(
    root,
    plugin_id,
    version="1.0.0",
    layer="department",
    depends_on=None,
    requires_tools=None,
    metrics=None,
    skill_name=None,
    workflow_yaml=None,
    extra_manifest=None,
):
    pdir = root / f"pkg-{plugin_id}-{version}"
    pdir.mkdir(parents=True, exist_ok=True)
    manifest = {
        "schema_version": 1,
        "id": plugin_id,
        "name": f"{plugin_id.title()} Plugin",
        "version": version,
        "layer": layer,
        "department": plugin_id,
        "description": f"Declarative {plugin_id} assets",
        "min_wbo_version": "0.4.0",
    }
    if depends_on:
        manifest["depends_on"] = depends_on
    if requires_tools:
        manifest["requires_tools"] = requires_tools
    if extra_manifest:
        manifest.update(extra_manifest)
    (pdir / "plugin.yaml").write_text(
        yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    if metrics:
        (pdir / "metrics").mkdir(exist_ok=True)
        (pdir / "metrics" / "catalog.yaml").write_text(
            yaml.safe_dump({"schema_version": 1, "metrics": metrics}, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
    if skill_name:
        sdir = pdir / "skills" / skill_name
        sdir.mkdir(parents=True, exist_ok=True)
        (sdir / "SKILL.md").write_text(
            f"---\nname: {skill_name}\ndescription: Skill {skill_name} from {plugin_id}\n---\n# {skill_name}\n\nUnique token {plugin_id}_{skill_name}_{version}.\n",
            encoding="utf-8",
        )
    if workflow_yaml:
        (pdir / "workflows").mkdir(exist_ok=True)
        name, content = workflow_yaml
        (pdir / "workflows" / name).write_text(content, encoding="utf-8")
    return pdir


def test_declarative_plugin_guards_and_active_set_policy(tmp_path):
    ws = tmp_path / "ws"
    init_workspace(ws)

    # 1. Reject executable fields and command-arg tool probes
    bad_exec = _make_plugin(ws.parent, "badexec", extra_manifest={"validators": [{"id": "v1"}]})
    with pytest.raises(ValueError, match="Declarative plugins cannot register executable"):
        install_plugin(ws, bad_exec)

    bad_probe = _make_plugin(
        ws.parent,
        "badprobe",
        requires_tools=[{"name": "odps-agent", "command": "odps-agent", "version_args": ["--version"]}],
    )
    with pytest.raises(ValueError, match="command arguments/probes are not permitted"):
        install_plugin(ws, bad_probe)

    # 2. Configure workspace policy requiring baseline >= 1.1.0 and allowing only baseline + ads
    policy = {
        "schema_version": 1,
        "required_plugins": [{"id": "wanba-base", "layer": "baseline", "min_version": "1.1.0"}],
        "allowed_plugins": {
            "wanba-base": {"min_version": "1.0.0", "max_version": "2.0.0"},
            "ads": {"min_version": "1.0.0"},
        },
        "require_numeric_checks_for_outputs": True,
    }
    (ws / "manifests" / "workspace-policy.yaml").write_text(
        yaml.safe_dump(policy, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )

    # Workspace fails validation before required baseline is installed
    assert not validate_active_plugin_set(ws)["ok"]
    assert not validate_workspace(ws)["ok"]

    # Installing baseline 1.0.0 is rejected because policy requires >= 1.1.0
    base_10 = _make_plugin(
        ws.parent,
        "wanba-base",
        version="1.0.0",
        layer="baseline",
        metrics=[
            {
                "id": "canonical.spend_yuan",
                "title": "Canonical Spend",
                "unit": "元",
                "approved_formula": "spend",
                "inputs": {"spend": {"allowed_aggregations": ["sum"]}},
            }
        ],
    )
    with pytest.raises(ValueError, match="violates workspace policy version bounds"):
        install_plugin(ws, base_10)

    # Install baseline 1.0.0 as inactive? Baseline is always active, so install 1.1.0 and 1.2.0
    base_11 = _make_plugin(
        ws.parent,
        "wanba-base",
        version="1.1.0",
        layer="baseline",
        metrics=[
            {
                "id": "canonical.spend_yuan",
                "title": "Canonical Spend",
                "unit": "元",
                "approved_formula": "spend",
                "inputs": {"spend": {"allowed_aggregations": ["sum"]}},
            }
        ],
    )
    base_12 = _make_plugin(
        ws.parent,
        "wanba-base",
        version="1.2.0",
        layer="baseline",
        metrics=[
            {
                "id": "canonical.spend_yuan",
                "title": "Canonical Spend v1.2",
                "unit": "元",
                "approved_formula": "spend",
                "inputs": {"spend": {"allowed_aggregations": ["sum"]}},
            }
        ],
    )
    install_plugin(ws, base_11)
    install_plugin(ws, base_12)
    assert validate_active_plugin_set(ws)["ok"]

    # Baseline cannot be disabled
    with pytest.raises(ValueError, match="cannot be disabled"):
        set_plugin_enabled(ws, "wanba-base", False)

    # Unallowed plugin is rejected
    rogue = _make_plugin(ws.parent, "rogue", version="1.0.0", layer="department")
    with pytest.raises(ValueError, match="not permitted by workspace-policy allowed_plugins"):
        install_plugin(ws, rogue)

    # Department plugin attempting to spoof canonical.* namespace is rejected
    spoof_ads = _make_plugin(
        ws.parent,
        "ads",
        version="0.9.0",
        layer="department",
        metrics=[
            {
                "id": "canonical.hijack",
                "title": "Hijack",
                "unit": "元",
                "approved_formula": "x",
                "inputs": {"x": {"allowed_aggregations": ["sum"]}},
            }
        ],
    )
    with pytest.raises(ValueError):
        install_plugin(ws, spoof_ads)

    # Valid ads plugin depending on wanba-base >= 1.2.0
    ads_10 = _make_plugin(
        ws.parent,
        "ads",
        version="1.0.0",
        layer="department",
        depends_on=[{"id": "wanba-base", "min_version": "1.2.0"}],
        requires_tools=["python"],
        metrics=[
            {
                "id": "ads.spend_wan",
                "title": "Ads Spend 10k",
                "derives_from": "canonical.spend_yuan",
                "unit": "万元",
                "approved_formula": "spend / 10000",
                "inputs": {"spend": {"allowed_aggregations": ["sum"]}},
            }
        ],
        skill_name="roi-review",
    )
    install_plugin(ws, ads_10)
    assert validate_active_plugin_set(ws)["ok"]

    # Rolling back wanba-base to 1.1.0 is blocked because active ads@1.0.0 requires >= 1.2.0
    with pytest.raises(ValueError, match="requires wanba-base within"):
        pin_plugin_version(ws, "wanba-base", "1.1.0")

    # Disabling ads allows pinning wanba-base back to 1.1.0
    set_plugin_enabled(ws, "ads", False)
    pinned = pin_plugin_version(ws, "wanba-base", "1.1.0")
    assert pinned["active_version"] == "1.1.0"
    assert validate_active_plugin_set(ws)["ok"]


def test_namespaced_plugin_workflow_and_run_asset_archiving(tmp_path):
    ws = tmp_path / "ws"
    init_workspace(ws)

    csv_path = tmp_path / "spend.csv"
    csv_path.write_text("channel,spend\ndouyin,50000\n", encoding="utf-8")
    ing = ingest_source(ws, csv_path)

    wf_content = """id: ads-weekly
name: Ads Weekly
version: 1.0.0
description: Run ads workflow from plugin namespace
steps:
  - id: analyze
    type: skill
    name: ads:roi-review
    task: Analyze ROI
  - id: publish
    type: output
    path: outputs/ads-weekly.md
    require_numeric_check: true
"""
    ads_v1 = _make_plugin(
        tmp_path,
        "ads",
        version="1.0.0",
        layer="department",
        skill_name="roi-review",
        workflow_yaml=("weekly.yaml", wf_content),
        metrics=[
            {
                "id": "ads.spend_wan",
                "title": "Ads Spend 10k",
                "unit": "万元",
                "approved_formula": "spend / 10000",
                "inputs": {"spend": {"allowed_aggregations": ["sum"]}},
            }
        ],
    )
    assert main(["plugin", "install", str(ads_v1), "-w", str(ws)]) == 0
    assert main(["plugin", "check", "-w", str(ws)]) == 0

    # Search finds plugin Skill with plugin attribution
    hits = search_workspace(ws, "ads_roi-review_1.0.0")
    assert any(h["path"].startswith("plugin:ads/") and h.get("plugin") == "ads@1.0.0" for h in hits)

    # Start namespaced workflow run
    started = start_run(ws, "ads:weekly.yaml")
    rid = started["run_id"]
    assert started["workflow_plugin"] == "ads"
    assert started["workflow_path"] == "ads:weekly.yaml"

    # Upgrade ads plugin to 2.0.0 and disable it later — archived v1.0.0 assets remain retrievable in run dir!
    ads_v2 = _make_plugin(
        tmp_path,
        "ads",
        version="2.0.0",
        layer="department",
        skill_name="roi-review",
        workflow_yaml=("weekly.yaml", wf_content),
        metrics=[
            {
                "id": "ads.spend_wan",
                "title": "Ads Spend 10k v2",
                "unit": "万元",
                "approved_formula": "spend / 10000",
                "inputs": {"spend": {"allowed_aggregations": ["sum"]}},
            }
        ],
    )
    install_plugin(ws, ads_v2)

    archived_skill = ws / f".wbo/runs/{rid}/plugin-assets/ads/skills/roi-review/SKILL.md"
    archived_metrics = ws / f".wbo/runs/{rid}/metrics-catalog.json"
    archived_lock = ws / f".wbo/runs/{rid}/plugins-lock.json"
    assert archived_skill.is_file()
    assert "ads_roi-review_1.0.0" in archived_skill.read_text(encoding="utf-8")
    assert archived_metrics.is_file()
    assert archived_lock.is_file()

    record_step(ws, rid, "analyze", "started")
    record_step(ws, rid, "analyze", "completed", "Done")
    record_step(ws, rid, "publish", "started")
    rep_rel = started["resolved_outputs"]["publish"]
    man_rel = started["resolved_numeric_manifests"]["publish"]
    (ws / rep_rel).parent.mkdir(parents=True, exist_ok=True)
    (ws / rep_rel).write_text("# Weekly\n\n投入：5.0 万元\n", encoding="utf-8")
    record_step(ws, rid, "publish", "completed")

    manifest = {
        "schema_version": 1,
        "require_metrics": True,
        "report": {"path": rep_rel},
        "sources": {"s": {"source_id": ing["source_id"], "version": ing["source_sha256"]}},
        "checks": [
            {
                "id": "c1",
                "metric_id": "ads.spend_wan",
                "target": {"anchor": "投入："},
                "unit": "万元",
                "decimals": 1,
                "inputs": {"spend": {"source": "s", "column": "spend", "filters": {"channel": "douyin"}, "aggregation": "sum"}},
            }
        ],
    }
    (ws / man_rel).write_text(yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False), encoding="utf-8")
    done = finish_run(ws, rid, "completed")
    assert done["status"] == "completed"

    # Tampering with archived plugin asset is caught by show_run
    archived_skill.write_text("tampered", encoding="utf-8")
    with pytest.raises(ValueError, match="Archived plugin asset changed"):
        show_run(ws, rid)


def test_plugin_init_scaffolds_valid_department_and_baseline_plugins(tmp_path):
    from pathlib import Path
    from wbo.plugins import init_plugin

    ws = tmp_path / "ws"
    init_workspace(ws)
    assert (ws / "skills" / "plugin-authoring" / "SKILL.md").is_file()
    assert (ws / "templates" / "plugins" / "metrics.yaml").is_file()

    # 1. Refuse scaffolding inside a WBO workspace or inside the WBO public repo
    with pytest.raises(ValueError, match="outside any WBO workspace"):
        init_plugin(ws / "nested-plugin", "lucky")
    repo_root = Path(__file__).resolve().parents[1]
    with pytest.raises(ValueError, match="outside the WBO source checkout"):
        init_plugin(repo_root / "inside-checkout-plugin", "lucky")

    # 2. Scaffold department plugin via CLI outside workspace and install zero-edit
    lucky_dir = tmp_path / "wbo-plugin-lucky"
    assert main(["plugin", "init", str(lucky_dir), "--id", "lucky", "--name", "Lucky Department", "--department", "lucky"]) == 0
    assert (lucky_dir / "plugin.yaml").is_file()
    assert (lucky_dir / ".gitignore").is_file()

    # Refuse overwriting existing plugin.yaml
    with pytest.raises(FileExistsError):
        init_plugin(lucky_dir, "lucky")

    # Scaffold baseline plugin as well
    base_dir = tmp_path / "wbo-plugin-base"
    assert main(["plugin", "init", str(base_dir), "--id", "wanba-base", "--layer", "baseline"]) == 0

    assert main(["plugin", "install", str(base_dir), "-w", str(ws)]) == 0
    assert main(["plugin", "install", str(lucky_dir), "-w", str(ws)]) == 0
    assert main(["plugin", "check", "-w", str(ws)]) == 0
    assert main(["metrics", "validate", "-w", str(ws)]) == 0
    assert main(["workflows", "validate", "-w", str(ws)]) == 0
    assert validate_workspace(ws)["ok"]


def test_cohort_export_is_declarative_and_validated(tmp_path):
    ws = tmp_path / "ws"
    init_workspace(ws)
    plugin = _make_plugin(ws.parent, "cohort-demo")
    (plugin / "cohorts").mkdir()
    (plugin / "cohorts" / "cohorts.yaml").write_text(
        yaml.safe_dump({"schema_version": 1, "cohorts": [{
            "id": "active_payers", "label": "Active payers", "aliases": ["payers"],
            "entity_grain": "account_id", "required_scope": ["period", "tenant"],
            "allowed_measure_types": ["cardinality"], "definition": "Accounts with a payment."
        }]}, sort_keys=False), encoding="utf-8")
    manifest = yaml.safe_load((plugin / "plugin.yaml").read_text(encoding="utf-8"))
    manifest["exports"] = {"cohorts_dir": "cohorts"}
    (plugin / "plugin.yaml").write_text(yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")
    installed = install_plugin(ws, plugin)
    assert installed["status"] == "installed"
    assert validate_active_plugin_set(ws)["ok"]
    snapshot = ws / ".wbo" / "plugins" / "cohort-demo" / "1.0.0"
    (snapshot / "cohorts" / "cohorts.yaml").write_text(
        "schema_version: 1\ncohorts:\n  - id: bad\n    label: Bad\n    entity_grain: account\n    required_scope: [period]\n    definition: Bad\n    hooks: [evil]\n",
        encoding="utf-8")
    assert not validate_active_plugin_set(ws)["ok"]


def test_cohort_contract_rejects_duplicate_yaml_keys(tmp_path):
    ws=tmp_path/"ws"
    init_workspace(ws)
    plugin=_make_plugin(ws.parent,"cohort-duplicate")
    (plugin/"cohorts").mkdir()
    (plugin/"cohorts"/"bad.yaml").write_text(
        "schema_version: 1\ncohorts: []\ncohorts: []\n",encoding="utf-8")
    manifest=yaml.safe_load((plugin/"plugin.yaml").read_text(encoding="utf-8"))
    manifest["exports"]={"cohorts_dir":"cohorts"}
    (plugin/"plugin.yaml").write_text(yaml.safe_dump(manifest,sort_keys=False),encoding="utf-8")
    install_plugin(ws,plugin)
    assert not validate_active_plugin_set(ws)["ok"]
