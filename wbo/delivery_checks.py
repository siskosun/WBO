"""Bind deterministic output gates to the same report and table views."""
from __future__ import annotations

import json
import shutil

from .data_quality import validate_data_quality
from .report_evidence import validate_report_evidence
from .util import safe_path, sha256_file
from .validation_common import read_manifest


def _source_views(sources):
    keys = set()
    for source in sources.values():
        if not source.get("registry_source_id") or not source.get("registry_version"):
            raise ValueError("Joint quality/numeric verification requires registered source_id + version")
        keys.add((source["registry_source_id"], source["registry_version"],
                  json.dumps(source["table_view"], sort_keys=True)))
    return keys


def _archive(workspace, run_id, step_id, suffix, result):
    original = safe_path(workspace, result["manifest"])
    target = safe_path(workspace, f".wbo/runs/{run_id}/delivery/{step_id}.{suffix}.yaml")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(original, target)
    if sha256_file(target) != result["manifest_sha256"]:
        raise ValueError(f"{suffix} manifest changed while archiving: {result['manifest']}")
    return target.relative_to(workspace).as_posix()


def _assert_file(workspace, path, expected):
    candidate = safe_path(workspace, path)
    if not candidate.is_file() or sha256_file(candidate) != expected:
        raise ValueError(f"File missing or changed during delivery verification: {path}")


def verify_delivery(workspace, run_id, step_id, numeric, *, quality_path=None, evidence_path=None,
                    require_query_receipts=False):
    result = {}
    # The legacy numeric command accepts its existing schema; joined gates additionally
    # reject ambiguous YAML mappings and bind the exact bytes that were checked.
    _, _, numeric_sha = read_manifest(workspace, numeric["manifest"])
    if numeric_sha != numeric["manifest_sha256"]:
        raise ValueError("Numeric manifest changed during delivery verification")
    if quality_path is not None:
        quality = validate_data_quality(workspace, quality_path, require_query_receipts=require_query_receipts)
        if not quality["ok"]:
            raise ValueError(f"Data quality verification failed: {quality['errors']}")
        if _source_views(quality["sources"]) != _source_views(numeric["sources"]):
            raise ValueError("Data quality and numeric manifests must reference identical registered source versions and table views")
        used_sources = {
            item["source"]
            for check in numeric["checks"]
            for item in check["inputs"].values()
            if item["kind"] == "source"
        }
        if used_sources != set(numeric["sources"]):
            raise ValueError("Every declared numeric source must be used by at least one numeric check")
        quality["manifest_snapshot_path"] = _archive(workspace, run_id, step_id, "quality", quality)
        for index, receipt in enumerate(quality["query_receipts"].values(), start=1):
            receipt["manifest_snapshot_path"] = _archive(workspace, run_id, step_id, f"query-{index}", receipt)
        result["data_quality"] = quality
    if evidence_path is not None:
        evidence = validate_report_evidence(workspace, evidence_path,
                                            expected_report_path=numeric["report"]["path"],
                                            expected_numeric_manifest=numeric["manifest"],
                                            numeric_verdict=numeric)
        if not evidence["ok"]:
            raise ValueError(f"Report evidence verification failed: {evidence['errors']}")
        evidence["manifest_snapshot_path"] = _archive(workspace, run_id, step_id, "evidence", evidence)
        result["evidence"] = evidence

    _assert_file(workspace, numeric["manifest"], numeric["manifest_sha256"])
    _assert_file(workspace, numeric["report"]["path"], numeric["report"]["sha256"])
    for source in numeric["sources"].values():
        _assert_file(workspace, source["path"], source["sha256"])
    if "data_quality" in result:
        quality = result["data_quality"]
        _assert_file(workspace, quality["manifest"], quality["manifest_sha256"])
        for receipt in quality["query_receipts"].values():
            _assert_file(workspace, receipt["manifest"], receipt["manifest_sha256"])
            _assert_file(workspace, receipt["sql"]["path"], receipt["sql"]["sha256"])
            _assert_file(workspace, receipt["result"]["path"], receipt["result"]["sha256"])
    if "evidence" in result:
        evidence = result["evidence"]
        _assert_file(workspace, evidence["manifest"], evidence["manifest_sha256"])
        for claim in evidence["claims"]:
            for link in claim["evidence"]:
                if link["type"] == "wiki_claim":
                    _assert_file(workspace, link["note_path"], link["note_sha256"])
                    sources = link["sources"]
                else:
                    sources = [link] if link["type"] == "source" else []
                for source in sources:
                    _assert_file(workspace, source["original_path"], source["original_sha256"])
                    _assert_file(workspace, source["raw_path"], source["raw_sha256"])
    return result
