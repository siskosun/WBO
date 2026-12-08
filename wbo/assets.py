from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import shutil
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

import yaml

from .filesystem import ignore_platform_metadata, is_platform_metadata
from .util import safe_path, sha256_file

EXPORT_META_FILE = ".wbo-export.json"
FM_RE = re.compile(r"\A---\s*\n(.*?)\n---([ \t]*(?:\n|$))", re.S)


def _tree_hashes(root, *, ignore_names=()):
    ignored = set(ignore_names)
    return {
        path.relative_to(root).as_posix(): sha256_file(path)
        for path in root.rglob("*")
        if path.is_file() and not path.is_symlink() and path.name not in ignored and not is_platform_metadata(path)
    }


def _modified_export_files(target, current, meta):
    recorded = meta.get("exported_hashes")
    if not isinstance(recorded, dict):
        recorded = {}
    modified = {key for key in current.keys() | recorded.keys() if current.get(key) != recorded.get(key)}
    for relative in sorted(modified):
        # Only inspect paths already found inside the export directory.
        # Honor genuine assets recorded by earlier versions, even at a sidecar-like name.
        if Path(relative).name.casefold() == ".ds_store":
            modified.discard(relative)
    if modified:
        for path in target.rglob("._*"):
            relative = path.relative_to(target).as_posix()
            if relative in modified and is_platform_metadata(path) and sha256_file(path) == recorded.get(relative):
                modified.discard(relative)
    return sorted(modified)


def _contains_symlink(root):
    return root.is_symlink() or any(path.is_symlink() for path in root.rglob("*"))


def _workspace_key(workspace: Path) -> str:
    norm = os.path.normcase(str(Path(workspace).resolve()))
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def _rewrite_skill_name(skill_md_text: str, exported_name: str) -> str:
    match = FM_RE.match(skill_md_text)
    if not match:
        return skill_md_text
    data = yaml.safe_load(match.group(1))
    if not isinstance(data, dict):
        return skill_md_text
    data["name"] = exported_name
    dumped = yaml.safe_dump(data, allow_unicode=True, sort_keys=False).strip()
    return f"---\n{dumped}\n---{match.group(2)}{skill_md_text[match.end():]}"


def skill_update(workspace, builtin_root, name, apply=False):
    if not name or "/" in name or "\\" in name or name in {".", ".."}:
        raise ValueError("Skill name must be a single directory name.")
    builtin = builtin_root.resolve()
    raw_source = builtin_root / name
    if raw_source.is_symlink():
        raise ValueError("Built-in Skill must not be a symbolic link.")
    source = raw_source.resolve()
    if not source.is_relative_to(builtin) or not (source / "SKILL.md").is_file():
        raise FileNotFoundError(f"Built-in Skill not found: {name}")
    if _contains_symlink(source):
        raise ValueError("Built-in Skill contains a symbolic link; refusing to copy it.")
    target_root = workspace / "skills"
    if target_root.is_symlink() or not target_root.resolve().is_relative_to(workspace.resolve()):
        raise ValueError("Workspace skills directory escapes workspace.")
    target = target_root / name
    if target.is_symlink():
        raise ValueError("Refusing to update a symbolic-link Skill.")
    if target.is_dir() and _contains_symlink(target):
        raise ValueError("Workspace Skill contains a symbolic link; refusing to replace it.")
    source_hashes = _tree_hashes(source)
    target_hashes = _tree_hashes(target) if target.is_dir() else {}
    changed = sorted(path for path in set(source_hashes) | set(target_hashes) if source_hashes.get(path) != target_hashes.get(path))
    if not changed:
        return {"status": "current", "name": name, "changed_files": []}
    diff = []
    for relative in changed:
        old = target / relative
        new = source / relative
        try:
            old_lines = old.read_text(encoding="utf-8").splitlines(keepends=True) if old.is_file() else []
            new_lines = new.read_text(encoding="utf-8").splitlines(keepends=True) if new.is_file() else []
            diff.extend(
                difflib.unified_diff(
                    old_lines, new_lines, fromfile=f"workspace/{name}/{relative}", tofile=f"builtin/{name}/{relative}"
                )
            )
        except UnicodeDecodeError:
            diff.append(f"Binary file changed: {relative}\n")
    if not apply:
        return {"status": "preview", "name": name, "changed_files": changed, "diff": "".join(diff), "apply_required": True}
    target_root.mkdir(parents=True, exist_ok=True)
    temp = target_root / f".{name}.wbo-update-{uuid.uuid4().hex}"
    try:
        shutil.copytree(source, temp, ignore=ignore_platform_metadata)
    except Exception:
        if temp.exists():
            shutil.rmtree(temp)
        raise
    backup = None
    if target.exists():
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup_root = workspace / ".wbo" / "backups" / "skills" / name
        backup_root.mkdir(parents=True, exist_ok=True)
        backup = backup_root / f"{stamp}-{uuid.uuid4().hex[:8]}"
        target.rename(backup)
    try:
        temp.rename(target)
    except Exception:
        if backup and backup.exists() and not target.exists():
            backup.rename(target)
        if temp.exists():
            shutil.rmtree(temp)
        raise
    return {
        "status": "updated",
        "name": name,
        "changed_files": changed,
        "backup": backup.relative_to(workspace).as_posix() if backup else None,
    }


def detect_skill_targets():
    override = os.environ.get("WBO_SKILLS_DIR")
    if override:
        return [{"client": "WBO_SKILLS_DIR", "path": str(Path(override).expanduser().resolve())}]
    home = Path.home()
    candidates = [
        ("Agent Skills", home / ".agents" / "skills"),
        ("Codex", Path(os.environ.get("CODEX_HOME", str(home / ".codex"))) / "skills"),
        ("Claude Code", home / ".claude" / "skills"),
        ("Cursor", home / ".cursor" / "skills"),
        ("Gemini CLI", home / ".gemini" / "skills"),
    ]
    found = []
    seen = set()
    for label, path in candidates:
        if path.is_symlink():
            continue
        if (path.is_dir() or path.parent.is_dir()) and path.resolve() not in seen:
            seen.add(path.resolve())
            found.append({"client": label, "path": str(path.resolve())})
    return found


def _read_export_meta(target: Path) -> dict | None:
    meta_file = target / EXPORT_META_FILE
    if not meta_file.is_file() or meta_file.is_symlink():
        return None
    try:
        payload = json.loads(meta_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) and payload.get("managed_by") == "wbo-plugin-export" else None


def _export_plugin_skill(
    workspace: Path,
    ws_key: str,
    destination: Path,
    plugin_id: str,
    plugin_version: str,
    source_dir: Path,
    *,
    sync: bool,
    apply: bool,
    force_takeover: bool,
) -> dict:
    exported_name = f"wbo-{plugin_id}-{source_dir.name}"
    target = destination / exported_name
    if _contains_symlink(source_dir) or (target.exists() and _contains_symlink(target)):
        raise ValueError("Linked Skill trees are not supported")

    with tempfile.TemporaryDirectory(prefix="wbo-pstage-") as tmp:
        prepared = Path(tmp) / exported_name
        shutil.copytree(source_dir, prepared, ignore=ignore_platform_metadata)
        skill_md = prepared / "SKILL.md"
        skill_md.write_text(
            _rewrite_skill_name(skill_md.read_text(encoding="utf-8"), exported_name),
            encoding="utf-8",
        )
        proposed_hashes = _tree_hashes(prepared, ignore_names=(EXPORT_META_FILE,))

        if target.exists():
            if not target.is_dir():
                raise ValueError(f"Skill target is not a directory: {target}")
            meta = _read_export_meta(target)
            if meta is None:
                return {
                    "name": exported_name,
                    "plugin": f"{plugin_id}@{plugin_version}",
                    "status": "conflict_unmanaged",
                    "path": str(target),
                    "reason": "Target directory exists without WBO plugin export metadata; refusing to overwrite.",
                }
            current_hashes = _tree_hashes(target, ignore_names=(EXPORT_META_FILE,))
            user_modified = _modified_export_files(target, current_hashes, meta)
            other_owner = meta.get("workspace_key") != ws_key
            changed = sorted(
                k for k in (set(proposed_hashes) | set(current_hashes)) if proposed_hashes.get(k) != current_hashes.get(k)
            )

            if not changed and not user_modified:
                return {
                    "name": exported_name,
                    "plugin": f"{plugin_id}@{plugin_version}",
                    "status": "current_shared" if other_owner else "current",
                    "path": str(target),
                    "owner_workspace": meta.get("workspace"),
                    "changed_files": [],
                }

            if not sync:
                return {
                    "name": exported_name,
                    "plugin": f"{plugin_id}@{plugin_version}",
                    "status": "exists",
                    "path": str(target),
                    "owner_workspace": meta.get("workspace"),
                }

            diff = []
            for relative in changed:
                try:
                    old = (target / relative).read_text(encoding="utf-8").splitlines(keepends=True) if (target / relative).is_file() else []
                    new = (prepared / relative).read_text(encoding="utf-8").splitlines(keepends=True) if (prepared / relative).is_file() else []
                    diff.extend(difflib.unified_diff(old, new, fromfile="current/" + relative, tofile="proposed/" + relative))
                except UnicodeDecodeError:
                    diff.append("Binary change: " + relative + "\n")

            if other_owner and not force_takeover:
                return {
                    "name": exported_name,
                    "plugin": f"{plugin_id}@{plugin_version}",
                    "status": "conflict_other_workspace",
                    "path": str(target),
                    "owner_workspace": meta.get("workspace"),
                    "owner_plugin_version": meta.get("plugin_version"),
                    "changed_files": changed,
                    "user_modified_files": user_modified,
                    "diff": "".join(diff),
                    "reason": "Exported by another workspace with different content; pass --force-takeover to back up and replace.",
                }

            if user_modified and not force_takeover:
                return {
                    "name": exported_name,
                    "plugin": f"{plugin_id}@{plugin_version}",
                    "status": "conflict_user_modified",
                    "path": str(target),
                    "user_modified_files": user_modified,
                    "changed_files": changed,
                    "diff": "".join(diff),
                    "reason": "Exported files were modified locally; pass --force-takeover to back up and replace.",
                }

            if not apply:
                return {
                    "name": exported_name,
                    "plugin": f"{plugin_id}@{plugin_version}",
                    "status": "preview",
                    "path": str(target),
                    "changed_files": changed,
                    "user_modified_files": user_modified,
                    "takeover_from_workspace": meta.get("workspace") if other_owner else None,
                    "diff": "".join(diff),
                }

        elif not apply:
            return {
                "name": exported_name,
                "plugin": f"{plugin_id}@{plugin_version}",
                "status": "preview",
                "path": str(target),
                "changed_files": sorted(proposed_hashes),
            }

        # Apply export / sync atomically with backup
        new_meta = {
            "schema_version": 1,
            "managed_by": "wbo-plugin-export",
            "workspace": str(Path(workspace).resolve()),
            "workspace_key": ws_key,
            "plugin_id": plugin_id,
            "plugin_version": plugin_version,
            "source_skill": source_dir.name,
            "exported_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "exported_hashes": proposed_hashes,
        }
        (prepared / EXPORT_META_FILE).write_text(
            json.dumps(new_meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        destination.mkdir(parents=True, exist_ok=True)
        stage = destination / (".wbo-stage-" + uuid.uuid4().hex)
        backup = None
        try:
            shutil.copytree(prepared, stage)
            if target.exists():
                backup = destination / ".wbo-backups" / exported_name / uuid.uuid4().hex
                backup.parent.mkdir(parents=True, exist_ok=True)
                target.rename(backup)
            stage.rename(target)
        except Exception:
            if backup and backup.exists() and not target.exists():
                backup.rename(target)
            raise
        finally:
            if stage.exists():
                shutil.rmtree(stage, ignore_errors=True)

        result_item = {
            "name": exported_name,
            "plugin": f"{plugin_id}@{plugin_version}",
            "status": "synced" if backup else "exported",
            "path": str(target),
            "changed_files": sorted(proposed_hashes),
        }
        if backup:
            result_item["backup"] = str(backup)
        return result_item


def _prune_disabled_plugin_exports(
    ws_key: str,
    destination: Path,
    active_export_names: set[str],
    *,
    apply: bool,
    force_takeover: bool,
) -> list[dict]:
    pruned = []
    if not destination.is_dir():
        return pruned
    for entry in sorted(destination.iterdir()):
        if not entry.is_dir() or entry.is_symlink() or not entry.name.startswith("wbo-"):
            continue
        if entry.name in active_export_names:
            continue
        meta = _read_export_meta(entry)
        if meta is None:
            continue
        if meta.get("workspace_key") != ws_key:
            pruned.append(
                {
                    "name": entry.name,
                    "status": "skipped_other_workspace",
                    "path": str(entry),
                    "owner_workspace": meta.get("workspace"),
                }
            )
            continue
        current_hashes = _tree_hashes(entry, ignore_names=(EXPORT_META_FILE,))
        user_modified = _modified_export_files(entry, current_hashes, meta)
        if user_modified and not force_takeover:
            pruned.append(
                {
                    "name": entry.name,
                    "status": "dirty_preserved",
                    "path": str(entry),
                    "user_modified_files": user_modified,
                    "reason": "Disabled plugin Skill has local edits; preserved in place.",
                }
            )
            continue
        if not apply:
            pruned.append(
                {
                    "name": entry.name,
                    "status": "prune_preview",
                    "path": str(entry),
                    "user_modified_files": user_modified,
                }
            )
            continue
        backup = destination / ".wbo-backups" / entry.name / uuid.uuid4().hex
        backup.parent.mkdir(parents=True, exist_ok=True)
        entry.rename(backup)
        pruned.append({"name": entry.name, "status": "pruned", "path": str(entry), "backup": str(backup)})
    return pruned


def export_skills(
    workspace,
    destination,
    name=None,
    sync=False,
    apply=False,
    *,
    include_plugins=False,
    prune_plugins=False,
    force_takeover=False,
):
    if name and ("/" in name or "\\" in name or name in {".", ".."}):
        raise ValueError("Invalid Skill name")
    source_root = workspace / "skills"
    if source_root.is_symlink() or destination.is_symlink():
        raise ValueError("Unsafe Skill directory")
    if destination.resolve() == source_root.resolve() or destination.resolve().is_relative_to(source_root.resolve()):
        raise ValueError("Export destination must be outside workspace skills/")

    results = []
    ws_key = _workspace_key(workspace)

    if name and ":" in name:
        from .plugins import iter_active_plugins

        pid, sname = name.split(":", 1)
        matched = False
        for active_id, aver, snap, manifest, _ in iter_active_plugins(workspace):
            if active_id == pid:
                sdir = safe_path(snap, Path(manifest["exports"]["skills_dir"]) / sname)
                if (sdir / "SKILL.md").is_file():
                    results.append(
                        _export_plugin_skill(
                            workspace,
                            ws_key,
                            destination,
                            pid,
                            aver,
                            sdir,
                            sync=sync,
                            apply=apply,
                            force_takeover=force_takeover,
                        )
                    )
                    matched = True
                    break
        if not matched:
            raise FileNotFoundError(f"Active plugin Skill not found: {name}")
        return {"destination": str(destination.resolve()), "skills": results}

    folders = [source_root / name] if name else sorted(source_root.iterdir())
    for source in folders:
        if not source.is_dir() or not (source / "SKILL.md").is_file():
            if name:
                raise FileNotFoundError(f"Skill not found: {name}")
            continue
        target = destination / source.name
        if _contains_symlink(source) or (target.exists() and _contains_symlink(target)):
            raise ValueError("Linked Skill trees are not supported")
        a = _tree_hashes(source)
        b = _tree_hashes(target) if target.is_dir() else {}
        changed = sorted(k for k in a if a[k] != b.get(k))
        if target.exists() and not sync:
            results.append({"name": source.name, "status": "exists", "path": str(target)})
            continue
        item = {
            "name": source.name,
            "status": "preview" if changed else "current",
            "path": str(target),
            "changed_files": changed,
            "local_only_preserved": sorted(set(b) - set(a)),
        }
        if changed and not apply:
            diff = []
            for relative in changed:
                try:
                    old = (target / relative).read_text(encoding="utf-8").splitlines(keepends=True) if (target / relative).is_file() else []
                    new = (source / relative).read_text(encoding="utf-8").splitlines(keepends=True)
                    diff.extend(difflib.unified_diff(old, new, fromfile="current/" + relative, tofile="proposed/" + relative))
                except UnicodeDecodeError:
                    diff.append("Binary change: " + relative + "\n")
            item["diff"] = "".join(diff)
        if changed and apply:
            destination.mkdir(parents=True, exist_ok=True)
            stage = destination / (".wbo-stage-" + uuid.uuid4().hex)
            backup = None
            try:
                if target.exists():
                    if not target.is_dir():
                        raise ValueError("Skill target is not a directory")
                    shutil.copytree(target, stage)
                    shutil.copytree(source, stage, dirs_exist_ok=True, ignore=ignore_platform_metadata)
                    backup = destination / ".wbo-backups" / source.name / uuid.uuid4().hex
                    backup.parent.mkdir(parents=True, exist_ok=True)
                    target.rename(backup)
                else:
                    shutil.copytree(source, stage, ignore=ignore_platform_metadata)
                stage.rename(target)
                item["status"] = "synced" if backup else "exported"
                if backup:
                    item["backup"] = str(backup)
            except Exception:
                if backup and backup.exists() and not target.exists():
                    backup.rename(target)
                raise
            finally:
                if stage.exists():
                    shutil.rmtree(stage, ignore_errors=True)
        results.append(item)

    if not name and (include_plugins or prune_plugins):
        from .plugins import iter_active_plugins

        active_export_names = set()
        for pid, aver, snap, manifest, _ in iter_active_plugins(workspace):
            sroot = safe_path(snap, manifest["exports"]["skills_dir"])
            if not sroot.exists():
                continue
            for sdir in sorted(sroot.iterdir()):
                if sdir.is_dir() and (sdir / "SKILL.md").is_file():
                    exported_name = f"wbo-{pid}-{sdir.name}"
                    active_export_names.add(exported_name)
                    if include_plugins:
                        results.append(
                            _export_plugin_skill(
                                workspace,
                                ws_key,
                                destination,
                                pid,
                                aver,
                                sdir,
                                sync=sync,
                                apply=apply,
                                force_takeover=force_takeover,
                            )
                        )
        if prune_plugins:
            results.extend(
                _prune_disabled_plugin_exports(
                    ws_key, destination, active_export_names, apply=apply, force_takeover=force_takeover
                )
            )

    return {"destination": str(destination.resolve()), "skills": results}
