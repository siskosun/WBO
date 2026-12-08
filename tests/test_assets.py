from pathlib import Path
import yaml

from wbo.assets import export_skills, skill_update
from wbo.plugins import install_plugin, set_plugin_enabled
from wbo.workspace import builtin_skills,init_workspace

def test_skill_update_previews_then_backs_up_and_applies(tmp_path):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    target=workspace/"skills"/"material-ingest"/"SKILL.md"
    target.write_text(target.read_text(encoding="utf-8")+"\nLocal change.\n",encoding="utf-8")
    preview=skill_update(workspace,builtin_skills(),"material-ingest",apply=False)
    assert preview["status"]=="preview"
    assert "Local change" in target.read_text(encoding="utf-8")
    result=skill_update(workspace,builtin_skills(),"material-ingest",apply=True)
    assert result["status"]=="updated"
    assert result["backup"]
    assert "Local change" in (workspace/result["backup"]/"SKILL.md").read_text(encoding="utf-8")
    assert "Local change" not in target.read_text(encoding="utf-8")


def _build_skill_plugin(root, pid, ver, body):
    pdir = root / f"{pid}-{ver}"
    (pdir / "skills" / "roi").mkdir(parents=True, exist_ok=True)
    (pdir / "plugin.yaml").write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "id": pid,
                "name": pid.title(),
                "version": ver,
                "layer": "department",
                "min_wbo_version": "0.5.0",
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    (pdir / "skills" / "roi" / "SKILL.md").write_text(
        f"---\nname: roi\ndescription: ROI skill\n---\n# ROI\n{body}\n", encoding="utf-8"
    )
    return pdir


def test_plugin_skill_export_protects_cross_workspace_and_user_modified_files(tmp_path):
    ws_a = tmp_path / "ws_a"
    ws_b = tmp_path / "ws_b"
    shared_dest = tmp_path / "client_skills"
    init_workspace(ws_a)
    init_workspace(ws_b)

    ads_v1 = _build_skill_plugin(tmp_path, "ads", "1.0.0", "Version 1 body")
    ads_v2 = _build_skill_plugin(tmp_path, "ads", "2.0.0", "Version 2 body")
    install_plugin(ws_a, ads_v1)
    install_plugin(ws_b, ads_v2)

    # 1. Unmanaged user directory with colliding name wbo-ads-roi is never overwritten
    unmanaged = shared_dest / "wbo-ads-roi"
    unmanaged.mkdir(parents=True)
    (unmanaged / "SKILL.md").write_text("User custom unmanaged skill", encoding="utf-8")
    res_unmanaged = export_skills(ws_a, shared_dest, sync=True, apply=True, include_plugins=True)
    item = next(x for x in res_unmanaged["skills"] if x["name"] == "wbo-ads-roi")
    assert item["status"] == "conflict_unmanaged"
    assert (unmanaged / "SKILL.md").read_text(encoding="utf-8") == "User custom unmanaged skill"
    import shutil
    shutil.rmtree(unmanaged)

    # 2. Workspace A exports wbo-ads-roi (rewriting SKILL.md frontmatter name to wbo-ads-roi)
    res_a = export_skills(ws_a, shared_dest, sync=True, apply=True, include_plugins=True)
    item_a = next(x for x in res_a["skills"] if x["name"] == "wbo-ads-roi")
    assert item_a["status"] == "exported"
    exported_md = (shared_dest / "wbo-ads-roi" / "SKILL.md").read_text(encoding="utf-8")
    assert "name: wbo-ads-roi" in exported_md
    assert "Version 1 body" in exported_md

    # 3. Workspace B disables ads and runs prune_plugins -> NEVER deletes Workspace A's export!
    set_plugin_enabled(ws_b, "ads", False)
    res_prune_other = export_skills(ws_b, shared_dest, sync=True, apply=True, prune_plugins=True)
    item_skip = next(x for x in res_prune_other["skills"] if x["name"] == "wbo-ads-roi")
    assert item_skip["status"] == "skipped_other_workspace"
    assert (shared_dest / "wbo-ads-roi" / "SKILL.md").is_file()

    # 4. Workspace B re-enables ads@2.0.0 and runs sync -> blocked by cross-workspace conflict without force_takeover!
    set_plugin_enabled(ws_b, "ads", True)
    res_conflict = export_skills(ws_b, shared_dest, sync=True, apply=True, include_plugins=True)
    item_conf = next(x for x in res_conflict["skills"] if x["name"] == "wbo-ads-roi")
    assert item_conf["status"] == "conflict_other_workspace"
    assert "Version 1 body" in (shared_dest / "wbo-ads-roi" / "SKILL.md").read_text(encoding="utf-8")

    # 5. User manually edits Workspace A's exported SKILL.md -> Workspace A sync & prune both protect user edits!
    (shared_dest / "wbo-ads-roi" / "SKILL.md").write_text(exported_md + "\nHandwritten user note.\n", encoding="utf-8")
    install_plugin(ws_a, ads_v2)
    res_dirty_sync = export_skills(ws_a, shared_dest, sync=True, apply=True, include_plugins=True)
    assert next(x for x in res_dirty_sync["skills"] if x["name"] == "wbo-ads-roi")["status"] == "conflict_user_modified"

    set_plugin_enabled(ws_a, "ads", False)
    res_dirty_prune = export_skills(ws_a, shared_dest, sync=True, apply=True, prune_plugins=True)
    assert next(x for x in res_dirty_prune["skills"] if x["name"] == "wbo-ads-roi")["status"] == "dirty_preserved"
    assert "Handwritten user note." in (shared_dest / "wbo-ads-roi" / "SKILL.md").read_text(encoding="utf-8")

    # 6. Explicit force_takeover backs up user-modified files and applies Workspace B's ads@2.0.0, then clean prune archives it
    res_takeover = export_skills(ws_b, shared_dest, sync=True, apply=True, include_plugins=True, force_takeover=True)
    item_to = next(x for x in res_takeover["skills"] if x["name"] == "wbo-ads-roi")
    assert item_to["status"] == "synced"
    assert item_to["backup"]
    assert "Handwritten user note." in (Path(item_to["backup"]) / "SKILL.md").read_text(encoding="utf-8")
    assert "Version 2 body" in (shared_dest / "wbo-ads-roi" / "SKILL.md").read_text(encoding="utf-8")

    set_plugin_enabled(ws_b, "ads", False)
    res_clean_prune = export_skills(ws_b, shared_dest, sync=True, apply=True, prune_plugins=True)
    item_pruned = next(x for x in res_clean_prune["skills"] if x["name"] == "wbo-ads-roi")
    assert item_pruned["status"] == "pruned"
    assert not (shared_dest / "wbo-ads-roi").exists()
