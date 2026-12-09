"""Check report claim locations and evidence links, never semantic entailment."""
from __future__ import annotations

import re
from pathlib import Path

import yaml

from .report_numeric import validate_report_manifest
from .report_text import extract_report_blocks
from .review import reference_review_state
from .source_registry import load_registry, verify_reference
from .util import safe_path, sha256_file
from .validation_common import (LocatorMismatch, ManifestLoader, digest, error, fields, ident, normalize_text,
                                read_manifest, result_base, source_locator, text, workspace_file)

class EvidenceMismatch(ValueError):
    """Well-formed declaration whose evidence does not match."""


FRONTMATTER = re.compile(r"\A---[ \t]*\r?\n(.*?)^(?:---|\.\.\.)[ \t]*(?:\r?\n|\Z)", re.M | re.S)


def _direct_source(workspace, item):
    fields(item, required=("type", "source_id", "version", "locator"), label="source evidence")
    return {"type": "source", **source_locator(workspace, item["source_id"], item["version"], item["locator"])}


def _wiki_claim(workspace, item):
    fields(item, required=("type", "note_path", "note_sha256", "claim_id"), label="wiki claim evidence")
    note = workspace_file(workspace, item["note_path"])
    if not note.is_relative_to(safe_path(workspace, "wiki")) or note.suffix.lower() != ".md":
        raise ValueError("Wiki claim note must be a Markdown file under wiki/")
    expected = digest(item["note_sha256"], "note_sha256")
    if sha256_file(note) != expected:
        raise EvidenceMismatch("Wiki claim note hash mismatch")
    note_text = note.read_text(encoding="utf-8")
    match = FRONTMATTER.match(note_text)
    if not match:
        raise ValueError("Wiki claim note has no frontmatter")
    data = yaml.load(match.group(1), Loader=ManifestLoader)
    if not isinstance(data, dict) or not isinstance(data.get("claims"), list):
        raise ValueError("Wiki note has no claims list")
    claim_id = text(item["claim_id"], "claim_id")
    matches = [claim for claim in data["claims"] if isinstance(claim, dict) and claim.get("id") == claim_id]
    if len(matches) != 1:
        raise ValueError("Wiki claim ID must resolve uniquely in the pinned note")
    claim = matches[0]
    text(claim.get("statement"), "wiki claim statement")
    if claim.get("status") not in ("current", "historical"):
        raise ValueError("Wiki claim must be current or historical, not disputed or superseded")
    refs = data.get("sources")
    if not isinstance(refs, list):
        raise ValueError("Wiki note has no source references")
    if not isinstance(claim.get("evidence"), list) or not claim["evidence"]:
        raise ValueError("Wiki claim has no source evidence")
    registry = load_registry(workspace)
    declared = {}
    for ref in refs:
        if not isinstance(ref, dict):
            raise ValueError("Invalid wiki note source reference")
        source, errors = verify_reference(registry, ref)
        if errors:
            raise ValueError("Wiki note source reference is invalid: " + "; ".join(errors))
        declared[(ref["id"], ref["version"])] = source
    evidence = []
    review_states = []
    body = note_text[match.end():]
    for entry in claim["evidence"]:
        if not isinstance(entry, dict):
            raise ValueError("Wiki claim evidence must be a mapping")
        reference_key = (entry.get("source_id"), entry.get("version"))
        if reference_key not in declared:
            raise ValueError("Wiki claim evidence must match a declared note source")
        evidence.append(source_locator(workspace, entry["source_id"], entry["version"], entry.get("locator")))
        source = declared[reference_key]
        review_states.append({"source_id": source["source_id"], "version": entry["version"],
                              "latest_version": source["latest_version"],
                              "state": reference_review_state(source, entry["version"], data.get("source_reviews"), body)})
    declared_status = claim["status"]
    pending = next((item for item in review_states if item["state"] == "pending_review"), None)
    if declared_status == "current" and pending:
        raise EvidenceMismatch(
            "Wiki claim is pending review for "
            f"{pending['source_id']} {pending['version'][:12]} -> {pending['latest_version'][:12]}"
        )
    effective_status = (
        "historical"
        if declared_status == "historical" or any(item["state"] == "historical_acknowledged" for item in review_states)
        else "current"
    )
    if sha256_file(note) != expected:
        raise EvidenceMismatch("Wiki claim note changed during validation")
    return {"type": "wiki_claim", "note_path": note.relative_to(workspace).as_posix(),
            "note_sha256": expected, "claim_id": claim_id, "claim_status": effective_status,
            "declared_claim_status": declared_status,
            "source_review_states": review_states, "sources": evidence}


def _report_config(config):
    if isinstance(config, str):
        config = {"path": config}
    fields(config, required=("path",), optional=("sheet",), label="report")
    text(config["path"], "report.path")
    if "sheet" in config:
        text(config["sheet"], "report.sheet")
    return config


def validate_report_evidence(workspace, manifest_path, *, expected_report_path=None,
                             expected_numeric_manifest=None, numeric_verdict=None):
    """Standalone calls recompute numeric checks; workflow calls use the fresh run verdict.

    The verdict argument is an internal Python integration API, never a CLI-provided receipt.
    """
    workspace = Path(workspace).absolute()
    result = result_base(manifest_path)
    result.update(report=None, numeric_manifest=None, claims=[])
    try:
        data, relative, manifest_sha = read_manifest(workspace, manifest_path)
        result.update(manifest=relative, manifest_sha256=manifest_sha)
        fields(data, required=("schema_version", "report", "numeric_manifest", "claims"),
               label="report evidence manifest")
        report = _report_config(data["report"])
        path = workspace_file(workspace, report["path"])
        if expected_report_path is not None and path != safe_path(workspace, expected_report_path):
            raise EvidenceMismatch("Evidence report does not match the workflow deliverable")
        numeric_path = workspace_file(workspace, data["numeric_manifest"])
        if expected_numeric_manifest is not None and numeric_path != safe_path(workspace, expected_numeric_manifest):
            raise EvidenceMismatch("Evidence manifest must reference this run's numeric manifest")
        numeric_data, numeric_rel, numeric_sha = read_manifest(workspace, numeric_path)
        numeric_report = _report_config(numeric_data.get("report"))
        if (workspace_file(workspace, numeric_report["path"]) != path or
                numeric_report.get("sheet") != report.get("sheet")):
            raise EvidenceMismatch("Evidence and numeric manifests must select the same report and sheet")
        if numeric_verdict is None:
            numeric_verdict = validate_report_manifest(workspace, numeric_rel, require_pinned_sources=True,
                                                       expected_report_path=report["path"])
        if (not numeric_verdict["ok"] or numeric_verdict["manifest"] != numeric_rel
                or numeric_verdict["manifest_sha256"] != numeric_sha):
            raise EvidenceMismatch("Referenced numeric manifest did not pass current validation or changed")
        report_sha = sha256_file(path)
        if (numeric_verdict["report"]["path"] != path.relative_to(workspace).as_posix() or
                numeric_verdict["report"]["sha256"] != report_sha):
            raise EvidenceMismatch("Evidence report does not match the checked numeric report")
        result["report"] = {"path": path.relative_to(workspace).as_posix(), "sha256": report_sha,
                            "sheet": report.get("sheet")}
        result["numeric_manifest"] = {"path": numeric_rel, "sha256": numeric_sha}
        checks = {check["id"]: check for check in numeric_verdict["checks"] if check["status"] == "passed"}
        blocks = [normalize_text(block) for block in extract_report_blocks(path, report)]
        if not isinstance(data["claims"], list) or not data["claims"]:
            raise ValueError("Claims must be a non-empty list")
        seen = set()
        for claim in data["claims"]:
            fields(claim, required=("id", "statement", "target", "evidence"), label="report claim")
            cid = ident(claim["id"], "claim id")
            if cid in seen:
                raise ValueError(f"Duplicate claim ID: {cid}")
            seen.add(cid)
            statement = normalize_text(text(claim["statement"], "statement"))
            target = fields(claim["target"], required=("block_text",), optional=("block_index", "occurrence"),
                            label="claim target")
            block_text = normalize_text(text(target["block_text"], "block_text"))
            if statement not in block_text:
                raise ValueError(f"Claim {cid}: target must contain the actual statement")
            matches = [index for index, block in enumerate(blocks) if block == block_text]
            if "block_index" in target and "occurrence" in target:
                raise ValueError("Select block_index or occurrence, not both")
            if "block_index" in target:
                index = target["block_index"]
                if type(index) is not int or index not in matches:
                    raise EvidenceMismatch(f"Claim {cid}: block_index does not match the declared visible block")
            elif "occurrence" in target:
                occurrence = target["occurrence"]
                if type(occurrence) is not int or not 1 <= occurrence <= len(matches):
                    raise EvidenceMismatch(f"Claim {cid}: invalid or missing occurrence")
                index = matches[occurrence - 1]
            elif len(matches) == 1:
                index = matches[0]
            else:
                raise EvidenceMismatch(f"Claim {cid}: block not found or ambiguous")
            if not isinstance(claim["evidence"], list) or not claim["evidence"]:
                raise ValueError(f"Claim {cid}: evidence must be a non-empty list")
            links = []
            for item in claim["evidence"]:
                if not isinstance(item, dict):
                    raise ValueError("Evidence must be a mapping")
                if item.get("type") == "numeric_check":
                    fields(item, required=("type", "check_id"), label="numeric check evidence")
                    check_id = ident(item["check_id"], "check_id")
                    if check_id not in checks:
                        raise EvidenceMismatch(f"Claim {cid}: numeric check {check_id} did not pass")
                    links.append({"type": "numeric_check", "check_id": check_id,
                                  "numeric_manifest_sha256": numeric_sha})
                elif item.get("type") == "source":
                    links.append(_direct_source(workspace, item))
                elif item.get("type") == "wiki_claim":
                    links.append(_wiki_claim(workspace, item))
                else:
                    raise ValueError("Unsupported evidence type")
            result["claims"].append({"id": cid, "status": "evidence_linkage_passed",
                                     "report_block_index": index, "evidence": links,
                                     "semantic_correctness": "not_assessed"})
        if sha256_file(path) != report_sha or sha256_file(numeric_path) != numeric_sha:
            raise EvidenceMismatch("Report or numeric manifest changed during evidence verification")
        for source in numeric_verdict["sources"].values():
            if sha256_file(safe_path(workspace, source["path"])) != source["sha256"]:
                raise EvidenceMismatch("Numeric source changed during evidence verification")
        result.update(ok=True, status="passed")
        return result
    except (EvidenceMismatch, LocatorMismatch) as exc:
        result["status"] = "failed"
        result["errors"].append({"code": "EVIDENCE_MISMATCH", "message": str(exc)})
        return result
    except Exception as exc:
        return error(result, "INVALID_REPORT_EVIDENCE", exc)
