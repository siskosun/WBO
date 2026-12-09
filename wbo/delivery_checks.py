"""Bind deterministic output gates to the same report and table views."""
from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path
from uuid import uuid4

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


def archive_verified_manifests(workspace, run_id, steps, numeric, delivery):
    """Publish one complete set; receipt paths identify the archive a reader should open."""
    entries = []
    for index, step in enumerate(steps, start=1):
        sid = step["id"]
        if sid not in numeric:
            continue
        receipt = numeric[sid]
        entries.append((f"{index}.numeric.yaml", receipt["manifest_path"], receipt))
        for kind, check in delivery.get(sid, {}).items():
            entries.append((f"{index}.{kind}.yaml", check["manifest"], check))
            for number, query in enumerate(check.get("query_receipts", {}).values(), start=1):
                entries.append((f"{index}.query-{number}.yaml", query["manifest"], query))
    if not entries:
        return

    run_dir = safe_path(workspace, f".wbo/runs/{run_id}")
    # A retry after an interrupted log append must never overwrite an earlier archive.
    final = run_dir / f"verified-{uuid4().hex[:12]}"
    with tempfile.TemporaryDirectory(dir=run_dir) as temporary:
        staged = Path(temporary) / "manifests"
        staged.mkdir()
        for name, original, _ in entries:
            shutil.copyfile(safe_path(workspace, original), staged / name)
        for name, original, receipt in entries:
            if sha256_file(staged / name) != receipt["manifest_sha256"]:
                raise ValueError(f"Manifest changed while archiving: {original}")
        for sid, receipt in numeric.items():
            _verify_receipt_files(workspace, receipt, delivery.get(sid, {}))
        staged.rename(final)
    for name, _, receipt in entries:
        receipt["manifest_snapshot_path"] = (final / name).relative_to(workspace).as_posix()


def _assert_file(workspace, path, expected):
    candidate = safe_path(workspace, path)
    if not candidate.is_file() or sha256_file(candidate) != expected:
        raise ValueError(f"File missing or changed during delivery verification: {path}")


def verify_delivery(workspace, numeric, *, quality_path=None, evidence_path=None,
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
        result["data_quality"] = quality
    if evidence_path is not None:
        evidence = validate_report_evidence(workspace, evidence_path,
                                            expected_report_path=numeric["report"]["path"],
                                            expected_numeric_manifest=numeric["manifest"],
                                            numeric_verdict=numeric)
        if not evidence["ok"]:
            raise ValueError(f"Report evidence verification failed: {evidence['errors']}")
        result["evidence"] = evidence
    return result


def _verify_receipt_files(workspace, numeric, result):
    _assert_file(workspace, numeric["manifest_path"], numeric["manifest_sha256"])
    _assert_file(workspace, numeric["report_path"], numeric["report_sha256"])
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
