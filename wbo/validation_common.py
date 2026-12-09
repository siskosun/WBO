"""Strict declarative manifest parsing and locally verifiable source references."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

import yaml

from .source_registry import find_source, find_version, load_registry, verify_version
from .util import safe_path, sha256_file
from .report_text import markdown_source_map

MAX_MANIFEST_BYTES = 2 * 1024 * 1024
MAX_FILE_BYTES = 100 * 1024 * 1024
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}")
SHA256 = re.compile(r"[0-9a-fA-F]{64}")


class ManifestLoader(yaml.SafeLoader):
    """Reject duplicate keys instead of silently taking the last value."""


def _mapping(loader, node):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node)
        if not isinstance(key, str) or key in result:
            raise ValueError("Manifest mapping keys must be unique strings")
        result[key] = loader.construct_object(value_node)
    return result


ManifestLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)


def fields(value, *, required=(), optional=(), label="mapping"):
    if not isinstance(value, dict) or any(not isinstance(k, str) for k in value):
        raise ValueError(f"{label} must be a mapping with string keys")
    missing = set(required) - set(value)
    unknown = set(value) - set(required) - set(optional)
    if missing or unknown:
        raise ValueError(f"{label}: missing={sorted(missing)}, unknown={sorted(unknown)}")
    return value


def text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be non-empty text")
    return value


def ident(value, label):
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise ValueError(f"{label} must be an identifier")
    return value


def digest(value, label):
    if not isinstance(value, str) or not SHA256.fullmatch(value):
        raise ValueError(f"{label} must be a 64-hex SHA-256")
    return value.lower()


def workspace_file(workspace, relative, limit=MAX_FILE_BYTES):
    relative = text(relative, "path")
    if Path(relative).is_absolute():
        raise ValueError("Path must be workspace-relative")
    path = safe_path(workspace, relative)
    if not path.is_file() or path.stat().st_size > limit:
        raise ValueError(f"Missing file or size limit exceeded: {relative}")
    return path


def read_manifest(workspace, path):
    file = safe_path(workspace, path)
    if not file.is_file() or file.stat().st_size > MAX_MANIFEST_BYTES:
        raise ValueError(f"Missing manifest or size limit exceeded: {path}")
    content = file.read_bytes()
    if len(content) > MAX_MANIFEST_BYTES:
        raise ValueError("Manifest exceeds size limit")
    data = yaml.load(content.decode("utf-8-sig"), Loader=ManifestLoader)
    if not isinstance(data, dict) or type(data.get("schema_version")) is not int or data["schema_version"] != 1:
        raise ValueError("Manifest must declare schema_version: 1")
    return data, file.relative_to(workspace).as_posix(), hashlib.sha256(content).hexdigest()


def registered_version(workspace, source_id, version):
    source_id = text(source_id, "source_id")
    version = digest(version, "version")
    source = find_source(load_registry(workspace), source_id)
    record = find_version(source, version) if source else None
    if record is None:
        raise ValueError(f"Unknown registered source version: {source_id}@{version[:12]}")
    errors = verify_version(workspace, record, deep=True)
    if errors:
        raise ValueError("; ".join(errors))
    return record


def normalize_text(value):
    return " ".join(value.split())


class LocatorMismatch(ValueError):
    def __init__(self, field, message):
        self.field = field
        super().__init__(f"Source locator {field} {message}")


def _heading_matches(heading, requested):
    level, title = heading["level"], normalize_text(heading["title"])
    normalized = normalize_text(requested)
    return normalized == title or normalized == normalize_text("#" * level + " " + title)


def _locator_content(content, locator):
    heading = locator.get("raw_heading")
    if heading is None:
        # Quote-only locators intentionally retain the original raw-extraction
        # contract.  Generated tables and quoted code are legitimate source
        # excerpts when no document section was declared.
        return content

    source_map = markdown_source_map(content)
    lines = source_map["lines"]
    requested = text(heading, "raw_heading")
    headings = [value for value in source_map["headings"] if _heading_matches(value, requested)]
    if not headings:
        raise LocatorMismatch("raw_heading", "does not match an actual Markdown heading")
    if len(headings) != 1:
        raise LocatorMismatch("raw_heading", "matches multiple Markdown headings")
    target = headings[0]
    end = None
    for candidate in source_map["headings"]:
        if candidate["line"] > target["line"] and candidate["level"] <= target["level"]:
            end = candidate["line"]
            break
    return "\n".join(line for line_number, line in lines
                     if line_number >= target["content_start"] and (end is None or line_number < end))


def check_locator_text(content, locator):
    fields(locator, optional=("raw_heading", "quote"), label="source locator")
    if not locator:
        raise ValueError("Source locator requires raw_heading or quote")
    for field, value in locator.items():
        text(value, field)
    located = _locator_content(content, locator)
    quote = locator.get("quote")
    if quote is not None and normalize_text(quote) not in normalize_text(located):
        raise LocatorMismatch("quote", "does not match the selected extraction section")


def source_locator(workspace, source_id, version, locator):
    record = registered_version(workspace, source_id, version)
    raw_path = record.get("raw_path")
    if raw_path not in record.get("raw_sha256", {}):
        raise ValueError("Source version has no registered primary extraction")
    raw = workspace_file(workspace, raw_path)
    before = sha256_file(raw)
    check_locator_text(raw.read_text(encoding="utf-8"), locator)
    if sha256_file(raw) != before or before != record["raw_sha256"][raw_path]:
        raise ValueError("Source extraction changed during verification")
    return {"source_id": source_id, "version": digest(version, "version"),
            "original_path": record["original_path"], "original_sha256": record["sha256"],
            "raw_path": raw_path, "raw_sha256": before, "locator": locator}


def result_base(path):
    return {"schema_version": 1, "ok": False, "status": "error", "manifest": str(path),
            "manifest_sha256": None, "errors": [], "warnings": []}


def error(result, code, exc):
    result["errors"].append({"code": code, "message": str(exc)})
    result["ok"] = False
    result["status"] = "error"
    return result


def exit_code(result):
    return 0 if result["ok"] else 1 if result["status"] == "failed" else 2
