from __future__ import annotations

import copy
import hashlib
import json
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

import yaml

from . import __version__
from .filesystem import ignore_platform_metadata, is_platform_metadata
from .metrics import _load_metrics_from_dir, load_metrics_catalog
from .validation_common import ManifestLoader
from .util import atomic_write_text, file_lock, safe_path, sha256_file, write_json

PLUGIN_ID_RE = re.compile(r"^[a-z][a-z0-9-]{1,31}$")
VERSION_RE = re.compile(r"^[0-9]+(?:\.[0-9]+)*$")
TOOL_CMD_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
RESERVED_PLUGIN_IDS = {"wbo", "core", "builtin", "local", "canonical", "workspace", "plugin", "plugins"}
LAYERS = {"baseline", "department"}
FORBIDDEN_EXECUTABLE_KEYS = {"validators", "connectors", "commands", "hooks", "entrypoints", "scripts"}


def _now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def version_tuple(value: str):
    if not isinstance(value, str) or not VERSION_RE.fullmatch(value):
        raise ValueError(f"Invalid version string {value!r}; expected dot-separated integers")
    return tuple(int(part) for part in value.split("."))


def _version_in_bounds(version_str: str, min_version=None, max_version=None) -> bool:
    v = version_tuple(version_str)
    if min_version is not None and v < version_tuple(min_version):
        return False
    if max_version is not None and v > version_tuple(max_version):
        return False
    return True


def lock_path(workspace: Path) -> Path:
    return safe_path(workspace, "manifests/plugins-lock.json")


def policy_path(workspace: Path) -> Path:
    return safe_path(workspace, "manifests/workspace-policy.yaml")


def plugin_store_root(workspace: Path) -> Path:
    return safe_path(workspace, ".wbo/plugins")


def plugin_snapshot_dir(workspace: Path, plugin_id: str, version: str) -> Path:
    if not PLUGIN_ID_RE.fullmatch(plugin_id) or plugin_id in RESERVED_PLUGIN_IDS:
        raise ValueError(f"Invalid plugin ID: {plugin_id!r}")
    version_tuple(version)
    return safe_path(workspace, f".wbo/plugins/{plugin_id}/{version}")


def compute_tree_sha256(root: Path, *, include_platform_metadata: bool = False) -> str:
    root = Path(root)
    if not root.is_dir() or root.is_symlink():
        raise ValueError(f"Plugin directory is missing or symbolic link: {root}")
    entries = []
    for item in root.rglob("*"):
        if item.is_symlink():
            raise ValueError(f"Symbolic link is not allowed in plugin tree: {item}")
        if item.is_file() and (include_platform_metadata or not is_platform_metadata(item)):
            rel = item.relative_to(root).as_posix()
            entries.append((rel, sha256_file(item)))
    if not entries:
        raise ValueError("Plugin directory is empty")
    digest = hashlib.sha256()
    for rel, fsha in sorted(entries):
        digest.update(f"{rel}\0{fsha}\n".encode("utf-8"))
    return digest.hexdigest()


def _matches_tree_hash(root: Path, expected: str, asset_hash: str) -> bool:
    # Old locks may still include platform metadata in their full-tree hash.
    return expected == asset_hash or expected == compute_tree_sha256(root, include_platform_metadata=True)


def parse_plugin_manifest(plugin_root: Path) -> dict:
    plugin_root = Path(plugin_root)
    if not plugin_root.is_dir() or plugin_root.is_symlink():
        raise ValueError(f"Plugin root must be a regular directory: {plugin_root}")
    manifest_file = plugin_root / "plugin.yaml"
    if not manifest_file.is_file() or manifest_file.is_symlink():
        raise ValueError(f"Missing plugin.yaml in {plugin_root}")
    data = yaml.safe_load(manifest_file.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise ValueError("plugin.yaml must be a mapping with schema_version: 1")

    forbidden = sorted(FORBIDDEN_EXECUTABLE_KEYS & set(data))
    if forbidden:
        raise ValueError(
            f"Declarative plugins cannot register executable fields {forbidden}; "
            "executable validators require an L3 OS sandbox, and external CLIs belong in requires_tools"
        )

    pid = data.get("id")
    if not isinstance(pid, str) or not PLUGIN_ID_RE.fullmatch(pid) or pid in RESERVED_PLUGIN_IDS:
        raise ValueError(f"Invalid or reserved plugin id: {pid!r}")
    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ValueError(f"Plugin {pid!r} requires a non-empty name")
    ver = data.get("version")
    version_tuple(ver)
    layer = data.get("layer")
    if layer not in LAYERS:
        raise ValueError(f"Plugin {pid!r} layer must be 'baseline' or 'department'")
    dept = data.get("department", pid)
    if not isinstance(dept, str) or not dept.strip():
        raise ValueError(f"Plugin {pid!r} department must be a non-empty string")
    desc = data.get("description", "")
    if not isinstance(desc, str):
        raise ValueError(f"Plugin {pid!r} description must be a string")

    min_wbo = data.get("min_wbo_version")
    if min_wbo is not None:
        if version_tuple(min_wbo) > version_tuple(__version__):
            raise ValueError(f"Plugin {pid}@{ver} requires WBO {min_wbo} or newer; current is {__version__}")

    depends_raw = data.get("depends_on", [])
    if not isinstance(depends_raw, list):
        raise ValueError(f"Plugin {pid!r} depends_on must be a list")
    depends_on = []
    seen_deps = set()
    for dep in depends_raw:
        if not isinstance(dep, dict):
            raise ValueError(f"Plugin {pid!r} depends_on entries must be mappings")
        dep_id = dep.get("id")
        if not isinstance(dep_id, str) or not PLUGIN_ID_RE.fullmatch(dep_id) or dep_id == pid or dep_id in seen_deps:
            raise ValueError(f"Plugin {pid!r} has invalid or duplicate dependency id: {dep_id!r}")
        seen_deps.add(dep_id)
        min_v = dep.get("min_version")
        max_v = dep.get("max_version")
        if min_v is not None:
            version_tuple(min_v)
        if max_v is not None:
            version_tuple(max_v)
        if min_v is not None and max_v is not None and version_tuple(min_v) > version_tuple(max_v):
            raise ValueError(f"Plugin {pid!r} dependency {dep_id!r} min_version exceeds max_version")
        depends_on.append({"id": dep_id, "min_version": min_v, "max_version": max_v})

    tools_raw = data.get("requires_tools", [])
    if not isinstance(tools_raw, list):
        raise ValueError(f"Plugin {pid!r} requires_tools must be a list")
    requires_tools = []
    for item in tools_raw:
        if isinstance(item, str):
            cmd = item
        elif isinstance(item, dict):
            extra_keys = set(item) - {"name", "command"}
            if extra_keys:
                raise ValueError(
                    f"Plugin {pid!r} requires_tools entry contains unsupported fields {sorted(extra_keys)}; "
                    "command arguments/probes are not permitted in declarative manifests"
                )
            cmd = item.get("command") or item.get("name")
        else:
            raise ValueError(f"Plugin {pid!r} requires_tools entries must be command names")
        if not isinstance(cmd, str) or not TOOL_CMD_RE.fullmatch(cmd):
            raise ValueError(
                f"Plugin {pid!r} requires_tools command {cmd!r} must be a bare executable name without arguments or path separators"
            )
        if cmd not in requires_tools:
            requires_tools.append(cmd)

    exports_raw = data.get("exports", {})
    if not isinstance(exports_raw, dict):
        raise ValueError(f"Plugin {pid!r} exports must be a mapping")
    allowed_export_keys = {"skills_dir", "workflows_dir", "templates_dir", "metrics_dir", "cohorts_dir"}
    unknown_exports = set(exports_raw) - allowed_export_keys
    if unknown_exports:
        raise ValueError(f"Plugin {pid!r} exports has unsupported keys: {sorted(unknown_exports)}")
    defaults = {
        "skills_dir": "skills",
        "workflows_dir": "workflows",
        "templates_dir": "templates",
        "metrics_dir": "metrics",
        "cohorts_dir": "cohorts",
    }
    exports = {}
    for key, default_rel in defaults.items():
        rel = exports_raw.get(key, default_rel)
        if not isinstance(rel, str) or not rel.strip() or Path(rel).is_absolute():
            raise ValueError(f"Plugin {pid!r} export {key} must be a relative path")
        resolved = safe_path(plugin_root, rel)
        if resolved == plugin_root:
            raise ValueError(f"Plugin {pid!r} export {key} must point to a subdirectory")
        exports[key] = resolved.relative_to(plugin_root).as_posix()

    return {
        "schema_version": 1,
        "id": pid,
        "name": name.strip(),
        "version": ver,
        "layer": layer,
        "department": dept.strip(),
        "description": desc.strip(),
        "min_wbo_version": min_wbo,
        "depends_on": depends_on,
        "requires_tools": requires_tools,
        "exports": exports,
    }


def load_lock(workspace: Path) -> dict:
    path = lock_path(workspace)
    if not path.exists():
        return {"schema_version": 1, "plugins": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema_version") != 1 or not isinstance(data.get("plugins"), dict):
        raise ValueError("Invalid manifests/plugins-lock.json")
    return data


def save_lock(workspace: Path, lock_data: dict):
    ordered = {
        "schema_version": 1,
        "plugins": {k: lock_data["plugins"][k] for k in sorted(lock_data["plugins"])},
    }
    write_json(lock_path(workspace), ordered)


def load_workspace_policy(workspace: Path) -> dict:
    path = policy_path(workspace)
    if not path.exists():
        return {
            "exists": False,
            "required_plugins": [],
            "allowed_plugins": None,
            "require_numeric_checks_for_outputs": False,
            "require_authoritative_metrics_for_outputs": False,
            "require_tools_present": False,
        }
    if path.is_symlink():
        raise ValueError("manifests/workspace-policy.yaml must not be a symbolic link")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise ValueError("manifests/workspace-policy.yaml must be a mapping with schema_version: 1")

    req_raw = data.get("required_plugins", [])
    if not isinstance(req_raw, list):
        raise ValueError("workspace-policy required_plugins must be a list")
    required_plugins = []
    seen = set()
    for item in req_raw:
        if not isinstance(item, dict):
            raise ValueError("workspace-policy required_plugins entries must be mappings")
        pid = item.get("id")
        if not isinstance(pid, str) or not PLUGIN_ID_RE.fullmatch(pid) or pid in seen:
            raise ValueError(f"workspace-policy has invalid or duplicate required plugin id: {pid!r}")
        seen.add(pid)
        layer = item.get("layer")
        if layer is not None and layer not in LAYERS:
            raise ValueError(f"workspace-policy required plugin {pid!r} has invalid layer: {layer!r}")
        min_v = item.get("min_version")
        max_v = item.get("max_version")
        if min_v is not None:
            version_tuple(min_v)
        if max_v is not None:
            version_tuple(max_v)
        if min_v is not None and max_v is not None and version_tuple(min_v) > version_tuple(max_v):
            raise ValueError(f"workspace-policy required plugin {pid!r} min_version exceeds max_version")
        required_plugins.append({"id": pid, "layer": layer, "min_version": min_v, "max_version": max_v})

    allowed_raw = data.get("allowed_plugins")
    allowed_plugins = None
    if allowed_raw is not None:
        if not isinstance(allowed_raw, dict):
            raise ValueError("workspace-policy allowed_plugins must be a mapping keyed by plugin id")
        allowed_plugins = {}
        for pid, bounds in allowed_raw.items():
            if not isinstance(pid, str) or not PLUGIN_ID_RE.fullmatch(pid):
                raise ValueError(f"workspace-policy allowed_plugins has invalid plugin id: {pid!r}")
            bounds = bounds or {}
            if not isinstance(bounds, dict):
                raise ValueError(f"workspace-policy allowed_plugins[{pid!r}] must be a mapping")
            min_v = bounds.get("min_version")
            max_v = bounds.get("max_version")
            if min_v is not None:
                version_tuple(min_v)
            if max_v is not None:
                version_tuple(max_v)
            if min_v is not None and max_v is not None and version_tuple(min_v) > version_tuple(max_v):
                raise ValueError(f"workspace-policy allowed_plugins[{pid!r}] min_version exceeds max_version")
            allowed_plugins[pid] = {"min_version": min_v, "max_version": max_v}

    req_num = data.get("require_numeric_checks_for_outputs", False)
    if not isinstance(req_num, bool):
        raise ValueError("workspace-policy require_numeric_checks_for_outputs must be boolean")
    req_metrics = data.get("require_authoritative_metrics_for_outputs", False)
    if not isinstance(req_metrics, bool):
        raise ValueError("workspace-policy require_authoritative_metrics_for_outputs must be boolean")
    req_tools = data.get("require_tools_present", False)
    if not isinstance(req_tools, bool):
        raise ValueError("workspace-policy require_tools_present must be boolean")

    return {
        "exists": True,
        "required_plugins": required_plugins,
        "allowed_plugins": allowed_plugins,
        "require_numeric_checks_for_outputs": req_num,
        "require_authoritative_metrics_for_outputs": req_metrics,
        "require_tools_present": req_tools,
    }


def _validate_plugin_skills(plugin_id: str, snap_root: Path, skills_rel: str) -> list[str]:
    errors = []
    skills_dir = safe_path(snap_root, skills_rel)
    if not skills_dir.exists():
        return errors
    for folder in sorted(skills_dir.iterdir()):
        if not folder.is_dir():
            continue
        skill_md = folder / "SKILL.md"
        if not skill_md.is_file():
            errors.append(f"plugin:{plugin_id}/{skills_rel}/{folder.name}: missing SKILL.md")
            continue
        text = skill_md.read_text(encoding="utf-8", errors="replace")
        m = re.match(r"\A---\s*\n(.*?)\n---\s*(?:\n|$)", text, re.S)
        if not m:
            errors.append(f"plugin:{plugin_id}/{skills_rel}/{folder.name}/SKILL.md: missing YAML frontmatter")
            continue
        try:
            fm = yaml.safe_load(m.group(1))
        except yaml.YAMLError as exc:
            errors.append(f"plugin:{plugin_id}/{skills_rel}/{folder.name}/SKILL.md: invalid YAML: {exc}")
            continue
        if not isinstance(fm, dict) or not fm.get("name") or not fm.get("description"):
            errors.append(f"plugin:{plugin_id}/{skills_rel}/{folder.name}/SKILL.md: missing name or description")
        elif fm["name"] != folder.name:
            errors.append(f"plugin:{plugin_id}/{skills_rel}/{folder.name}/SKILL.md: name must match folder")
    return errors


def _validate_plugin_cohorts(plugin_id: str, snap_root: Path, cohorts_rel: str) -> list[str]:
    """Validate data-only cohort contracts. No expressions or executable hooks."""
    errors = []
    root = safe_path(snap_root, cohorts_rel)
    if not root.exists():
        return errors
    seen = set()
    for path in sorted(root.glob("*.yaml")) + sorted(root.glob("*.yml")):
        if is_platform_metadata(path) or not path.is_file():
            continue
        try:
            if path.stat().st_size > 256 * 1024:
                raise ValueError("file exceeds 256 KiB")
            data = yaml.load(path.read_text(encoding="utf-8"), Loader=ManifestLoader)
            if not isinstance(data, dict) or set(data) != {"schema_version", "cohorts"} or type(data["schema_version"]) is not int or data["schema_version"] != 1:
                raise ValueError("expected schema_version: 1 and cohorts only")
            if not isinstance(data["cohorts"], list):
                raise ValueError("cohorts must be a list")
            for cohort in data["cohorts"]:
                allowed = {"id", "label", "aliases", "entity_grain", "required_scope", "allowed_measure_types", "definition"}
                if not isinstance(cohort, dict) or set(cohort) - allowed or not {"id", "label", "entity_grain", "required_scope", "definition"} <= set(cohort):
                    raise ValueError("cohort has missing or unsupported fields")
                cid = cohort["id"]
                if not isinstance(cid, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{1,63}", cid) or cid in seen:
                    raise ValueError(f"invalid or duplicate cohort id: {cid!r}")
                seen.add(cid)
                for key in ("label", "entity_grain", "definition"):
                    if not isinstance(cohort[key], str) or not cohort[key].strip():
                        raise ValueError(f"{key} must be non-empty text")
                if not isinstance(cohort["required_scope"], list) or not cohort["required_scope"] or any(not isinstance(x, str) or not x.strip() for x in cohort["required_scope"]):
                    raise ValueError("required_scope must be a non-empty list of field names")
                if not isinstance(cohort.get("aliases", []), list) or any(not isinstance(x, str) or not x.strip() for x in cohort.get("aliases", [])):
                    raise ValueError("aliases must be a list of non-empty strings")
                measures = cohort.get("allowed_measure_types", ["cardinality"])
                if not isinstance(measures, list) or not measures or any(x not in {"cardinality", "sum", "mean", "median", "ratio", "rate", "retention", "roi", "expected_value"} for x in measures):
                    raise ValueError("invalid allowed_measure_types")
        except Exception as exc:
            errors.append(f"plugin:{plugin_id}/{cohorts_rel}/{path.name}: {exc}")
    return errors


def validate_active_plugin_set(
    workspace: Path,
    lock_data: dict | None = None,
    *,
    enforce_required_policy: bool = True,
    workspace_policy: dict | None = None,
) -> dict:
    workspace = Path(workspace).resolve()
    errors = []
    warnings = []
    missing_tools = []

    try:
        policy = load_workspace_policy(workspace) if workspace_policy is None else workspace_policy
    except Exception as exc:
        return {
            "ok": False,
            "errors": [f"Workspace policy error: {exc}"],
            "warnings": [],
            "missing_tools": [],
            "active_plugins": [],
        }

    try:
        lock = load_lock(workspace) if lock_data is None else lock_data
    except Exception as exc:
        return {
            "ok": False,
            "errors": [f"Plugin lockfile error: {exc}"],
            "warnings": [],
            "missing_tools": [],
            "active_plugins": [],
        }

    plugins_map = lock.get("plugins", {})
    active_manifests = {}
    metric_sources = []

    for pid, record in sorted(plugins_map.items()):
        if not isinstance(record, dict):
            errors.append(f"Invalid lock record for plugin {pid!r}")
            continue
        enabled = bool(record.get("enabled", False))
        active_ver = record.get("active_version")
        versions = record.get("versions", {})
        if not isinstance(active_ver, str) or active_ver not in versions:
            errors.append(f"Plugin {pid!r} active_version {active_ver!r} is not installed")
            continue
        if not enabled:
            if record.get("layer") == "baseline":
                errors.append(f"Baseline plugin {pid!r} cannot be disabled")
            continue

        ver_info = versions[active_ver]
        try:
            snap = plugin_snapshot_dir(workspace, pid, active_ver)
            if not snap.is_dir():
                errors.append(f"Plugin {pid}@{active_ver} snapshot directory is missing")
                continue
            actual_tree = compute_tree_sha256(snap)
            if not _matches_tree_hash(snap, ver_info.get("tree_sha256"), actual_tree):
                errors.append(
                    f"Plugin {pid}@{active_ver} integrity hash mismatch (expected {ver_info.get('tree_sha256')}, got {actual_tree})"
                )
                continue
            manifest = parse_plugin_manifest(snap)
        except Exception as exc:
            errors.append(f"Plugin {pid}@{active_ver}: {exc}")
            continue

        if manifest["id"] != pid or manifest["version"] != active_ver:
            errors.append(f"Plugin {pid}@{active_ver} manifest id/version mismatch")
            continue
        if manifest["layer"] != record.get("layer"):
            errors.append(f"Plugin {pid}@{active_ver} layer mismatch against lockfile")
            continue

        if policy["allowed_plugins"] is not None:
            bounds = policy["allowed_plugins"].get(pid)
            if bounds is None:
                errors.append(f"Plugin {pid!r} is not permitted by workspace-policy allowed_plugins")
            elif not _version_in_bounds(active_ver, bounds.get("min_version"), bounds.get("max_version")):
                errors.append(
                    f"Plugin {pid}@{active_ver} is outside workspace-policy allowed version bounds {bounds}"
                )

        errors.extend(_validate_plugin_skills(pid, snap, manifest["exports"]["skills_dir"]))
        errors.extend(_validate_plugin_cohorts(pid, snap, manifest["exports"]["cohorts_dir"]))
        active_manifests[pid] = (snap, manifest, ver_info["tree_sha256"])

        metrics_dir = safe_path(snap, manifest["exports"]["metrics_dir"])
        if metrics_dir.exists():
            metric_sources.append(
                {"plugin_id": pid, "layer": manifest["layer"], "metrics_dir": metrics_dir}
            )

        for cmd in manifest["requires_tools"]:
            if shutil.which(cmd) is None:
                msg = f"Plugin {pid}@{active_ver} requires external CLI tool {cmd!r}, which was not found on PATH"
                missing_tools.append({"plugin_id": pid, "tool": cmd})
                if policy["require_tools_present"]:
                    errors.append(msg)
                else:
                    warnings.append(msg)

    # Check plugin inter-dependencies & cycles
    for pid, (_, manifest, _) in active_manifests.items():
        for dep in manifest["depends_on"]:
            dep_id = dep["id"]
            if dep_id not in active_manifests:
                errors.append(f"Plugin {pid}@{manifest['version']} depends on active plugin {dep_id!r}, which is missing or disabled")
                continue
            dep_ver = active_manifests[dep_id][1]["version"]
            if not _version_in_bounds(dep_ver, dep.get("min_version"), dep.get("max_version")):
                errors.append(
                    f"Plugin {pid}@{manifest['version']} requires {dep_id} within "
                    f"[{dep.get('min_version') or '*'}, {dep.get('max_version') or '*'}], got {dep_ver}"
                )

    for pid in active_manifests:
        visited = []
        stack = [pid]
        while stack:
            curr = stack.pop()
            if curr in visited:
                if curr == pid:
                    errors.append(f"Plugin dependency cycle detected involving {pid!r}")
                    break
                continue
            visited.append(curr)
            if curr in active_manifests:
                for dep in active_manifests[curr][1]["depends_on"]:
                    stack.append(dep["id"])

    # Check required baseline plugins from workspace policy
    if enforce_required_policy:
        for req in policy["required_plugins"]:
            req_id = req["id"]
            if req_id not in active_manifests:
                errors.append(f"Workspace policy requires active plugin {req_id!r}, which is not installed or enabled")
                continue
            _, manifest, _ = active_manifests[req_id]
            if req.get("layer") and manifest["layer"] != req["layer"]:
                errors.append(
                    f"Workspace policy requires plugin {req_id!r} to have layer {req['layer']!r}, got {manifest['layer']!r}"
                )
            if not _version_in_bounds(manifest["version"], req.get("min_version"), req.get("max_version")):
                errors.append(
                    f"Workspace policy requires plugin {req_id} within "
                    f"[{req.get('min_version') or '*'}, {req.get('max_version') or '*'}], got {manifest['version']}"
                )

    # Validate merged metrics across active plugins + workspace
    metrics_result = load_metrics_catalog(workspace, plugin_sources=metric_sources)
    for merr in metrics_result["errors"]:
        errors.append(f"Metrics conflict: {merr}")

    active_summary = [
        {
            "id": pid,
            "version": manifest["version"],
            "layer": manifest["layer"],
            "department": manifest["department"],
            "tree_sha256": tsha,
        }
        for pid, (_, manifest, tsha) in sorted(active_manifests.items())
    ]
    return {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "missing_tools": missing_tools,
        "active_plugins": active_summary,
    }


def install_plugin(workspace: Path, source_path: str | Path, *, activate: bool = True) -> dict:
    workspace = Path(workspace).resolve()
    source = Path(source_path).expanduser()
    if source.is_symlink():
        raise ValueError(f"Plugin root must not be a symbolic link: {source}")
    src = source.resolve()
    manifest = parse_plugin_manifest(src)
    pid = manifest["id"]
    ver = manifest["version"]
    src_hash = compute_tree_sha256(src)

    with file_lock(lock_path(workspace)):
        lock = load_lock(workspace)
        dest = plugin_snapshot_dir(workspace, pid, ver)
        existing_record = lock["plugins"].get(pid)
        if existing_record and existing_record["layer"] != manifest["layer"]:
            raise ValueError(f"Cannot change plugin {pid!r} layer from {existing_record['layer']!r} to {manifest['layer']!r}")

        version_record = existing_record["versions"].get(ver) if existing_record else None
        pinned_hash = version_record["tree_sha256"] if version_record is not None else src_hash
        already_copied = dest.exists()
        if already_copied:
            dest_hash = compute_tree_sha256(dest)
            if dest_hash != src_hash or not _matches_tree_hash(dest, pinned_hash, dest_hash):
                raise ValueError(
                    f"Immutable plugin snapshot {pid}@{ver} already exists with a different tree_sha256; bump version in plugin.yaml"
                )
        elif not _matches_tree_hash(src, pinned_hash, src_hash):
            raise ValueError(f"Plugin {pid}@{ver} source does not match its stored tree_sha256")

        candidate = copy.deepcopy(lock)
        entry = candidate["plugins"].setdefault(
            pid,
            {
                "id": pid,
                "layer": manifest["layer"],
                "active_version": ver,
                "enabled": True if manifest["layer"] == "baseline" else bool(activate),
                "versions": {},
            },
        )
        entry["versions"][ver] = {
            "tree_sha256": pinned_hash,
            "installed_at": entry["versions"].get(ver, {}).get("installed_at", _now()),
            "manifest": manifest,
        }
        if activate or manifest["layer"] == "baseline":
            entry["active_version"] = ver
            entry["enabled"] = True

        stage = None
        if not already_copied:
            dest.parent.mkdir(parents=True, exist_ok=True)
            stage = dest.parent / f".stage-{ver}-{uuid.uuid4().hex[:8]}"
            # Restoring a missing legacy snapshot may require its old full tree.
            ignore = ignore_platform_metadata if pinned_hash == src_hash else None
            try:
                shutil.copytree(src, stage, symlinks=True, ignore=ignore)
                stage_hash = compute_tree_sha256(stage)
                if stage_hash != src_hash or not _matches_tree_hash(stage, pinned_hash, stage_hash):
                    raise ValueError("Plugin contents changed while staging snapshot")
                stage.rename(dest)
            finally:
                if stage.exists():
                    shutil.rmtree(stage, ignore_errors=True)

        try:
            # During bootstrap, allow installing one required plugin before remaining policy plugins are installed,
            # while still enforcing integrity, dependencies, allowed_plugins bounds, and metric namespace conflicts.
            policy = load_workspace_policy(workspace)
            for req in policy["required_plugins"]:
                if req["id"] == pid:
                    if req.get("layer") and manifest["layer"] != req["layer"]:
                        raise ValueError(f"Workspace policy requires {pid!r} layer={req['layer']!r}")
                    if entry["enabled"] and not _version_in_bounds(
                        entry["active_version"], req.get("min_version"), req.get("max_version")
                    ):
                        raise ValueError(f"Plugin {pid}@{entry['active_version']} violates workspace policy version bounds")
            check = validate_active_plugin_set(workspace, candidate, enforce_required_policy=False)
            if not check["ok"]:
                raise ValueError("; ".join(check["errors"]))
            save_lock(workspace, candidate)
        except Exception:
            if not already_copied and dest.exists():
                shutil.rmtree(dest, ignore_errors=True)
            raise

    full_check = validate_active_plugin_set(workspace)
    return {
        "status": "installed" if not already_copied else "unchanged",
        "id": pid,
        "version": ver,
        "layer": manifest["layer"],
        "tree_sha256": pinned_hash,
        "enabled": candidate["plugins"][pid]["enabled"],
        "active_version": candidate["plugins"][pid]["active_version"],
        "workspace_policy_satisfied": full_check["ok"],
        "warnings": full_check["warnings"],
    }


def set_plugin_enabled(workspace: Path, plugin_id: str, enabled: bool) -> dict:
    workspace = Path(workspace).resolve()
    with file_lock(lock_path(workspace)):
        lock = load_lock(workspace)
        if plugin_id not in lock["plugins"]:
            raise ValueError(f"Unknown installed plugin: {plugin_id!r}")
        candidate = copy.deepcopy(lock)
        record = candidate["plugins"][plugin_id]
        if not enabled and record.get("layer") == "baseline":
            raise ValueError(f"Baseline plugin {plugin_id!r} cannot be disabled")
        record["enabled"] = bool(enabled)
        policy = load_workspace_policy(workspace)
        if not enabled and any(r["id"] == plugin_id for r in policy["required_plugins"]):
            raise ValueError(f"Plugin {plugin_id!r} is required by workspace-policy and cannot be disabled")
        check = validate_active_plugin_set(workspace, candidate, enforce_required_policy=not enabled)
        if not check["ok"]:
            raise ValueError("; ".join(check["errors"]))
        save_lock(workspace, candidate)
    return {
        "status": "enabled" if enabled else "disabled",
        "id": plugin_id,
        "active_version": candidate["plugins"][plugin_id]["active_version"],
        "enabled": candidate["plugins"][plugin_id]["enabled"],
    }


def pin_plugin_version(workspace: Path, plugin_id: str, version: str) -> dict:
    workspace = Path(workspace).resolve()
    version_tuple(version)
    with file_lock(lock_path(workspace)):
        lock = load_lock(workspace)
        if plugin_id not in lock["plugins"]:
            raise ValueError(f"Unknown installed plugin: {plugin_id!r}")
        candidate = copy.deepcopy(lock)
        record = candidate["plugins"][plugin_id]
        if version not in record.get("versions", {}):
            raise ValueError(
                f"Plugin {plugin_id!r} version {version!r} is not installed (installed: {sorted(record.get('versions', {}))})"
            )
        previous = record["active_version"]
        record["active_version"] = version
        policy = load_workspace_policy(workspace)
        for req in policy["required_plugins"]:
            if req["id"] == plugin_id and not _version_in_bounds(version, req.get("min_version"), req.get("max_version")):
                raise ValueError(f"Pinning {plugin_id}@{version} violates workspace-policy required version bounds")
        check = validate_active_plugin_set(workspace, candidate, enforce_required_policy=False)
        if not check["ok"]:
            raise ValueError("; ".join(check["errors"]))
        save_lock(workspace, candidate)
    return {
        "status": "pinned",
        "id": plugin_id,
        "previous_version": previous,
        "active_version": version,
        "tree_sha256": candidate["plugins"][plugin_id]["versions"][version]["tree_sha256"],
    }


def list_plugins(workspace: Path) -> list[dict]:
    workspace = Path(workspace).resolve()
    lock = load_lock(workspace)
    items = []
    for pid in sorted(lock["plugins"]):
        rec = lock["plugins"][pid]
        aver = rec["active_version"]
        vinfo = rec["versions"].get(aver, {})
        items.append(
            {
                "id": pid,
                "layer": rec["layer"],
                "active_version": aver,
                "enabled": bool(rec.get("enabled")),
                "installed_versions": sorted(rec["versions"], key=version_tuple),
                "tree_sha256": vinfo.get("tree_sha256"),
                "department": vinfo.get("manifest", {}).get("department", pid),
            }
        )
    return items


def disabled_plugin_ids(workspace: Path) -> tuple[str, ...]:
    lock = load_lock(workspace)
    return tuple(sorted(pid for pid, rec in lock["plugins"].items() if not rec.get("enabled")))


def iter_active_plugins(workspace: Path):
    """Yield (plugin_id, active_version, snapshot_dir, manifest_dict, tree_sha256) for enabled plugins."""
    workspace = Path(workspace).resolve()
    lock = load_lock(workspace)
    for pid in sorted(lock["plugins"]):
        rec = lock["plugins"][pid]
        if not rec.get("enabled"):
            continue
        aver = rec["active_version"]
        vinfo = rec["versions"].get(aver, {})
        snap = plugin_snapshot_dir(workspace, pid, aver)
        if not snap.is_dir():
            continue
        manifest = vinfo.get("manifest") or parse_plugin_manifest(snap)
        yield pid, aver, snap, manifest, vinfo.get("tree_sha256")


def active_plugin_metric_sources(workspace: Path) -> list[dict]:
    sources = []
    for pid, _, snap, manifest, _ in iter_active_plugins(workspace):
        mdir = safe_path(snap, manifest["exports"]["metrics_dir"])
        if mdir.exists():
            sources.append({"plugin_id": pid, "layer": manifest["layer"], "metrics_dir": mdir})
    return sources


def resolve_skill_dir(workspace: Path, skill_ref: str, *, default_plugin: str | None = None) -> tuple[Path, str | None]:
    """Resolve 'skill_name' or 'plugin_id:skill_name' to (skill_directory, plugin_id_or_None)."""
    workspace = Path(workspace).resolve()
    if ":" in skill_ref:
        pid, name = skill_ref.split(":", 1)
        if not PLUGIN_ID_RE.fullmatch(pid) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,100}", name):
            raise ValueError(f"Invalid namespaced Skill reference: {skill_ref!r}")
        for active_id, _, snap, manifest, _ in iter_active_plugins(workspace):
            if active_id == pid:
                sdir = safe_path(snap, f"{manifest['exports']['skills_dir']}/{name}")
                if (sdir / "SKILL.md").is_file():
                    return sdir, pid
                raise ValueError(f"Plugin {pid!r} does not export Skill {name!r}")
        raise ValueError(f"Skill {skill_ref!r} references missing or disabled plugin {pid!r}")

    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,100}", skill_ref):
        raise ValueError(f"Invalid Skill name: {skill_ref!r}")
    if default_plugin:
        for active_id, _, snap, manifest, _ in iter_active_plugins(workspace):
            if active_id == default_plugin:
                candidate = safe_path(snap, f"{manifest['exports']['skills_dir']}/{skill_ref}")
                if (candidate / "SKILL.md").is_file():
                    return candidate, default_plugin
    local = safe_path(workspace, f"skills/{skill_ref}")
    if (local / "SKILL.md").is_file():
        return local, None
    raise ValueError(f"Missing Skill: {skill_ref}")


def init_plugin(
    destination: str | Path,
    plugin_id: str,
    *,
    name: str | None = None,
    layer: str = "department",
    department: str | None = None,
) -> dict:
    """Scaffold a valid declarative WBO plugin repository outside workspaces and the public checkout."""
    if not isinstance(plugin_id, str) or not PLUGIN_ID_RE.fullmatch(plugin_id) or plugin_id in RESERVED_PLUGIN_IDS:
        raise ValueError(f"Invalid or reserved plugin id: {plugin_id!r}")
    if layer not in LAYERS:
        raise ValueError(f"Plugin layer must be 'department' or 'baseline', got {layer!r}")
    display_name = (name or f"{plugin_id.replace('-', ' ').title()} Plugin").strip()
    dept = (department or plugin_id).strip()
    if not display_name or not dept:
        raise ValueError("Plugin name and department must be non-empty strings")

    raw_dest = Path(destination).expanduser()
    if raw_dest.is_symlink():
        raise ValueError(f"Symbolic link destination is not allowed: {raw_dest}")
    root = raw_dest.resolve()
    repo_root = Path(__file__).resolve().parents[1].resolve()
    if root.is_relative_to(repo_root) and (repo_root / ".git").exists():
        raise ValueError("Create the plugin outside the WBO source checkout.")
    for ancestor in (root, *root.parents):
        if (ancestor / ".wbo" / "config.json").exists():
            raise ValueError("Create the plugin in an independent directory outside any WBO workspace.")
    if (root / "plugin.yaml").exists():
        raise FileExistsError(f"Plugin manifest already exists: {root / 'plugin.yaml'}")

    root.mkdir(parents=True, exist_ok=True)
    metric_ns = "canonical" if layer == "baseline" else plugin_id
    skill_slug = f"{plugin_id}-analysis"
    wf_filename = f"{plugin_id}-report.yaml"

    manifest_payload = {
        "schema_version": 1,
        "id": plugin_id,
        "name": display_name,
        "version": "0.1.0",
        "layer": layer,
        "department": dept,
        "description": f"Declarative {dept} metrics, Skills, Workflows and templates.",
        "min_wbo_version": "0.5.0",
        "depends_on": [],
        "requires_tools": [],
        "exports": {
            "skills_dir": "skills",
            "workflows_dir": "workflows",
            "templates_dir": "templates",
            "metrics_dir": "metrics",
            "cohorts_dir": "cohorts",
        },
    }

    metrics_yaml = f"""schema_version: 1

# Authoritative {dept} metric definitions ({metric_ns}.* namespace).
# Formulas allow only input role names, numeric literals, parentheses and + - * / operators.
metrics:
  - id: {metric_ns}.sample_total
    title: "{display_name} Sample Total"
    unit: "元"
    approved_formula: "amount"
    required_filters: ["period"]
    inputs:
      amount:
        allowed_aggregations: ["sum"]
        # Lock long-table metric rows or wide-table column names as needed:
        # required_filter_values:
        #   metric: "sample_total"
        # allowed_columns: ["amount"]

  - id: {metric_ns}.sample_ratio_pct
    title: "{display_name} Sample Ratio (%)"
    derives_from: {metric_ns}.sample_total
    unit: "%"
    approved_formula: "(numerator / denominator) * 100"
    required_filters: ["period"]
    align_filters: ["period"]
    inputs:
      numerator:
        allowed_aggregations: ["sum"]
      denominator:
        allowed_aggregations: ["sum"]
"""

    skill_md = f"""---
name: {skill_slug}
description: Perform {dept} analysis using approved metric contracts and source-linked evidence.
metadata:
  version: "0.1.0"
  min_wbo_version: "0.5.0"
---
# {display_name} Analysis

1. Run wbo metrics list to inspect active `{metric_ns}.*` metric formulas, units and required filter dimensions.
2. Export query results from authorized department tools into workspace CSV, TSV or XLSX files, then register them with wbo ingest <file>.
3. Create a numeric check manifest binding registered `source_id` + `version` and authoritative `metric_id` entries before delivering reports.
"""

    workflow_yaml = f"""id: {plugin_id}-report
name: "{display_name} Verified Report"
version: "0.1.0"
description: "Compile and verify a {dept} report against pinned sources and approved metrics."
steps:
  - id: analyze
    type: skill
    name: {plugin_id}:{skill_slug}
    task: Gather registered source tables and draft the {dept} analysis report.
  - id: confirm_release
    type: user_approval
    prompt: Review metric definitions, scope qualifications and final conclusions before release.
    risk_level: medium
    impact: Produces an official {dept} deliverable report.
  - id: deliver_report
    type: output
    path: outputs/{plugin_id}-report.md
    require_numeric_check: true
"""

    template_md = f"""# {display_name} Report

## Key Figures

- Sample Total: 0 元
- Sample Ratio: 0.00%

## Scope and Assumptions
"""

    gitignore_txt = (
        "# Never commit raw business data or secrets to a plugin repository\n"
        "*.csv\n*.tsv\n*.xlsx\n*.xls\n*.parquet\n*.docx\n*.pptx\n*.pdf\n"
        ".env\n.env.*\n__pycache__/\n*.pyc\n.DS_Store\n"
    )

    readme_md = f"""# {display_name} (`{plugin_id}`)

Declarative WBO `{layer}` plugin for `{dept}`.

## Structure

- `plugin.yaml`: plugin identity, version, dependencies and external CLI tool names.
- `metrics/`: authoritative `{metric_ns}.*` metric formulas, units, input roles and dimension alignment rules.
- `skills/`: reusable Agent Skills (`{plugin_id}:<skill>`).
- `workflows/`: declarative workflows (`{plugin_id}:<workflow.yaml>`) with report numeric gates.
- `templates/`: reusable report templates.

## Install and validate

```bash
wbo plugin install "{root}" -w <workspace>
wbo plugin check -w <workspace>
wbo metrics validate -w <workspace>
wbo workflows validate -w <workspace>
wbo validate -w <workspace>
```

Bump `version` in `plugin.yaml` whenever changing any file before reinstalling; installed `id@version` snapshots are immutable.
"""

    files = {
        "plugin.yaml": yaml.safe_dump(manifest_payload, allow_unicode=True, sort_keys=False),
        f"metrics/{plugin_id}-metrics.yaml": metrics_yaml,
        f"skills/{skill_slug}/SKILL.md": skill_md,
        f"workflows/{wf_filename}": workflow_yaml,
        "templates/report-template.md": template_md,
        ".gitignore": gitignore_txt,
        "README.md": readme_md,
    }
    created = []
    for rel, content in files.items():
        target = safe_path(root, rel)
        if not target.exists():
            atomic_write_text(target, content)
            created.append(rel)

    parsed = parse_plugin_manifest(root)
    allowed_prefixes = {"canonical", plugin_id} if layer == "baseline" else {plugin_id}
    _, metric_errors = _load_metrics_from_dir(root / "metrics", f"plugin:{plugin_id}/metrics", allowed_prefixes=allowed_prefixes)
    if metric_errors:
        raise ValueError("Scaffolded plugin failed metric validation: " + "; ".join(metric_errors))

    return {
        "status": "initialized",
        "plugin_dir": str(root),
        "id": parsed["id"],
        "name": parsed["name"],
        "version": parsed["version"],
        "layer": parsed["layer"],
        "department": parsed["department"],
        "created": created,
    }


def resolve_workflow_file(workspace: Path, workflow_ref: str) -> tuple[Path, str | None, str]:
    """Resolve 'file.yaml' or 'plugin_id:file.yaml' to (path, plugin_id_or_None, display_ref)."""
    workspace = Path(workspace).resolve()
    if ":" in workflow_ref:
        pid, rel = workflow_ref.split(":", 1)
        if not PLUGIN_ID_RE.fullmatch(pid) or not rel or ":" in rel or Path(rel).is_absolute():
            raise ValueError(f"Invalid namespaced Workflow reference: {workflow_ref!r}")
        for active_id, _, snap, manifest, _ in iter_active_plugins(workspace):
            if active_id == pid:
                wf_root = safe_path(snap, manifest["exports"]["workflows_dir"])
                candidate = safe_path(wf_root, rel)
                if candidate.is_file() and not is_platform_metadata(candidate.resolve()):
                    norm_rel = candidate.relative_to(wf_root).as_posix()
                    return candidate, pid, f"{pid}:{norm_rel}"
                raise ValueError(f"Workflow {rel!r} not found in plugin {pid!r}")
        raise ValueError(f"Workflow {workflow_ref!r} references missing or disabled plugin {pid!r}")

    wf_root = safe_path(workspace, "workflows")
    candidate = safe_path(wf_root, workflow_ref)
    if not candidate.is_file() or is_platform_metadata(candidate.resolve()):
        raise ValueError("Workflow must be an existing file under workflows/ or <plugin_id>:<workflow.yaml>.")
    return candidate, None, candidate.relative_to(workspace).as_posix()
