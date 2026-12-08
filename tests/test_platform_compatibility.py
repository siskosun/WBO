import json
import os
import subprocess
import sys
import unicodedata

import pytest
import yaml

from wbo.assets import export_skills, skill_update
from wbo.guide import render_guide
from wbo.kc import correct_workspace, lint_workspace
from wbo.plugins import (
    compute_tree_sha256,
    init_plugin,
    install_plugin,
    load_lock,
    lock_path,
    plugin_snapshot_dir,
    resolve_workflow_file,
    save_lock,
    validate_active_plugin_set,
)
from wbo.runs import list_runs, start_run
from wbo.search import search_workspace
from wbo.validate import validate_workspace
from wbo.workspace import builtin_skills, init_workspace


APPLEDOUBLE = bytes.fromhex("000516070002000000000000000000000000000000000002")


def write_sidecar(path, content=b""):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(APPLEDOUBLE + content)
    return path


def test_system_metadata_does_not_affect_workspace_discovery(tmp_path, capsys):
    workspace = tmp_path / "workspace"
    original = write_sidecar(workspace / "knowledge/concepts/._metadata.md")
    init_workspace(workspace)
    assert original.exists()
    assert not (workspace / "wiki/concepts/._metadata.md").exists()

    note = workspace / "wiki/concepts/._legitimate.md"
    note.write_text(
        "---\ntitle: Verified sample\ntype: concept\nstatus: stable\ntags: [sample]\n---\n"
        "# Verified sample\n\nplatformscopekeyword\n",
        encoding="utf-8",
    )
    with (workspace / "index.md").open("a", encoding="utf-8") as index:
        index.write("\n- [Verified sample](wiki/concepts/._legitimate.md)\n")
    assert lint_workspace(workspace, strict=True) == 0
    capsys.readouterr()

    sidecar = write_sidecar(workspace / "wiki/concepts/._legitimate-copy.md", b"platformscopekeyword " * 20)
    write_sidecar(workspace / "workflows/._example.yaml")
    write_sidecar(workspace / "metrics/._sample.yaml")
    write_sidecar(workspace / "report-checks/._sample.numeric.yaml")
    write_sidecar(workspace / "templates/._sample.md")
    (workspace / "templates/.DS_Store").write_bytes(b"Finder")
    (workspace / "skills/material-ingest/.DS_Store").write_bytes(b"Finder")

    assert lint_workspace(workspace, strict=True) == 0
    assert sidecar.name not in capsys.readouterr().out
    assert validate_workspace(workspace)["ok"]
    guide = render_guide(workspace)
    assert ".DS_Store" not in guide
    assert "._sample.md" not in guide
    assert "._example.yaml" not in guide
    matches = search_workspace(workspace, "platformscopekeyword", top_k=1, scope="wiki")
    assert matches[0]["path"] == note.relative_to(workspace).as_posix()
    with pytest.raises(ValueError, match="non-protected note"):
        correct_workspace(workspace, "platformscopekeyword", target=sidecar.relative_to(workspace).as_posix())
    assert skill_update(workspace, builtin_skills(), "material-ingest")["status"] == "current"
    assert sidecar.exists()

    result = subprocess.run(
        [sys.executable, "-m", "wbo", "query", "platformscopekeyword", "--limit", "1", "-w", str(workspace)],
        capture_output=True, check=True, env={**os.environ, "PYTHONUTF8": "1"},
    )
    query = json.loads(result.stdout)
    assert query["total_results"] == 1
    assert note.name in json.dumps(query["results"])
    assert sidecar.name not in json.dumps(query)


def test_plugin_metadata_is_excluded_without_allowing_asset_changes(tmp_path):
    workspace = tmp_path / "workspace"
    init_workspace(workspace)
    source = tmp_path / "plugin"
    plugin = init_plugin(source, "fixture")
    source_skill = next((source / "skills").glob("*/SKILL.md")).parent
    genuine_asset = source_skill / "._legitimate.md"
    genuine_asset.write_text("# Skill reference\n", encoding="utf-8")
    (source_skill / ".DS_Store").write_bytes(b"Finder")
    relative_sidecar = "templates/._portable.md"
    write_sidecar(source / relative_sidecar)

    installed = install_plugin(workspace, source)
    snapshot = plugin_snapshot_dir(workspace, plugin["id"], plugin["version"])
    snapshot_skill = snapshot / source_skill.relative_to(source)
    assert not (snapshot / relative_sidecar).exists()
    assert not (snapshot_skill / ".DS_Store").exists()
    assert (snapshot_skill / genuine_asset.name).is_file()

    # Finder can add metadata at any time, including to an installed snapshot.
    metadata = snapshot_skill / ".DS_Store"
    metadata.write_bytes(b"Finder")
    (snapshot / "workflows/.DS_Store").write_text("id: ignored\n", encoding="utf-8")
    write_sidecar(snapshot / "workflows/._draft.yaml")
    write_sidecar(snapshot / "metrics/._metric.yaml")
    write_sidecar(snapshot / relative_sidecar)
    lock_before = lock_path(workspace).read_bytes()
    assert validate_active_plugin_set(workspace)["ok"]
    workflow = next((snapshot / "workflows").glob("[!.]*.yaml"))
    assert start_run(workspace, f"fixture:{workflow.name}")["workflow_plugin"] == "fixture"
    for name in (".DS_Store", ".DS_Store.", "._draft.yaml"):
        with pytest.raises(ValueError, match="not found"):
            resolve_workflow_file(workspace, f"fixture:{name}")
    with pytest.raises(ValueError, match="Invalid namespaced Workflow"):
        resolve_workflow_file(workspace, "fixture:.DS_Store::$DATA")
    assert install_plugin(workspace, source)["tree_sha256"] == installed["tree_sha256"]
    assert lock_path(workspace).read_bytes() == lock_before

    destination = tmp_path / "export"
    export = export_skills(workspace, destination, sync=True, apply=True, include_plugins=True)
    plugin_export = next(entry for entry in export["skills"] if entry.get("plugin"))
    exported = destination / plugin_export["name"]
    assert not (exported / metadata.name).exists()
    (exported / metadata.name).write_bytes(b"Finder")
    exported_again = export_skills(workspace, destination, sync=True, include_plugins=True)
    assert next(entry for entry in exported_again["skills"] if entry.get("plugin"))["status"] == "current"

    # An old lock whose original digest included sidecars can still be read and reinstalled.
    legacy_lock = load_lock(workspace)
    legacy_record = legacy_lock["plugins"][plugin["id"]]["versions"][plugin["version"]]
    legacy_record["tree_sha256"] = compute_tree_sha256(snapshot, include_platform_metadata=True)
    save_lock(workspace, legacy_lock)
    lock_before = lock_path(workspace).read_bytes()
    assert validate_active_plugin_set(workspace)["ok"]
    assert install_plugin(workspace, source)["tree_sha256"] == legacy_record["tree_sha256"]
    assert lock_path(workspace).read_bytes() == lock_before

    for asset in (genuine_asset, snapshot_skill / genuine_asset.name):
        asset.write_text("Changed Skill reference\n", encoding="utf-8")
    assert not validate_active_plugin_set(workspace)["ok"]
    with pytest.raises(ValueError, match="different tree_sha256"):
        install_plugin(workspace, source)
    assert lock_path(workspace).read_bytes() == lock_before


@pytest.mark.parametrize("first,second,diagnostic", [
    (
        {"path": "outputs/Metrics.md"},
        {"path": "outputs/metrics.md"},
        "output",
    ),
    (
        {"path": "outputs/Café.md"},
        {"path": unicodedata.normalize("NFD", "outputs/Café.md")},
        "output",
    ),
    (
        {"path": "outputs/summary.md", "numeric_manifest": "report-checks/Monthly.numeric.yaml"},
        {"path": "outputs/other.md", "numeric_manifest": "report-checks/monthly.numeric.yaml"},
        "numeric manifest",
    ),
    (
        {"path": "outputs/summary.md", "numeric_manifest": "outputs/Monthly.numeric.yaml"},
        {"path": "outputs/monthly.numeric.yaml"},
        "output",
    ),
])
def test_run_start_rejects_portable_path_collisions(tmp_path, first, second, diagnostic):
    workspace = tmp_path / "workspace"
    init_workspace(workspace)
    workflow = {
        "id": "collision",
        "name": "Collision",
        "version": "1.0.0",
        "description": "Portable destination check",
        "steps": [
            {"id": "first", "type": "output", **first},
            {"id": "second", "type": "output", **second},
        ],
    }
    (workspace / "workflows/collision.yaml").write_text(yaml.safe_dump(workflow, allow_unicode=True), encoding="utf-8")
    with pytest.raises(ValueError, match=f"Duplicate resolved {diagnostic} path"):
        start_run(workspace, "collision.yaml")
    assert not list_runs(workspace)


@pytest.mark.parametrize("output, diagnostic", [
    ("outputs/Metrics.md.", "ending in a dot or space"),
    ("outputs/Metrics.md ", "ending in a dot or space"),
    ("outputs/Reports./Metrics.md", "ending in a dot or space"),
    ("outputs/Metrics.md::$DATA", "contains a colon"),
])
def test_run_start_rejects_ambiguous_windows_path_components(tmp_path, output, diagnostic):
    workspace = tmp_path / "workspace"
    init_workspace(workspace)
    workflow = {
        "id": "invalid-path",
        "name": "Invalid destination",
        "version": "1.0.0",
        "description": "Windows filename aliases",
        "steps": [{"id": "save", "type": "output", "path": output}],
    }
    (workspace / "workflows/invalid.yaml").write_text(yaml.safe_dump(workflow), encoding="utf-8")
    with pytest.raises(ValueError, match=diagnostic):
        start_run(workspace, "invalid.yaml")
    assert not list_runs(workspace)
