import hashlib

import yaml

from wbo.ingest import ingest_source
from wbo.report_evidence import validate_report_evidence
from wbo.source_registry import find_source, find_version, load_registry, reference
from wbo.workspace import init_workspace


def _dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(value, allow_unicode=True, sort_keys=False), encoding="utf-8")


def _case(tmp_path):
    workspace = tmp_path / "workspace"
    init_workspace(workspace)
    original = workspace / "inbox" / "price.md"
    original.write_text("## Price\n\nStandard price is 100 USD.\n", encoding="utf-8")
    first = ingest_source(workspace, original)
    original.write_text("## Price\n\nStandard price is 140 USD.\n", encoding="utf-8")
    second = ingest_source(workspace, original)

    registry = load_registry(workspace)
    source = find_source(registry, first["source_id"])
    old = find_version(source, first["source_sha256"])
    latest = find_version(source, second["source_sha256"])
    metadata = {
        "title": "Price",
        "sources": [reference(source, old)],
        "claims": [{
            "id": "price",
            "statement": "Standard price is 100 USD.",
            "status": "current",
            "recorded_at": "2026-12-09",
            "evidence": [{
                "source_id": source["source_id"],
                "version": old["sha256"],
                "locator": {"raw_heading": "## Price", "quote": "Standard price is 100 USD."},
            }],
        }],
    }
    note = workspace / "wiki" / "concepts" / "price.md"
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text("---\n" + yaml.safe_dump(metadata, sort_keys=False) + "---\n\nPrice note.\n", encoding="utf-8")

    report = workspace / "outputs" / "report.md"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text("Spend: 100 USD\n\nPrice conclusion.\n", encoding="utf-8")
    numeric = {
        "schema_version": 1,
        "report": {"path": "outputs/report.md"},
        "sources": {},
        "checks": [{
            "id": "spend",
            "target": {"anchor": "Spend: "},
            "unit": "USD",
            "decimals": 0,
            "inputs": {"v": {"value": "100"}},
            "formula": "v",
        }],
    }
    _dump(workspace / "report-checks" / "report.numeric.yaml", numeric)
    evidence = {
        "schema_version": 1,
        "report": {"path": "outputs/report.md"},
        "numeric_manifest": "report-checks/report.numeric.yaml",
        "claims": [{
            "id": "delivery-price",
            "statement": "Price conclusion.",
            "target": {"block_text": "Price conclusion."},
            "evidence": [
                {"type": "numeric_check", "check_id": "spend"},
                {
                    "type": "wiki_claim",
                    "note_path": "wiki/concepts/price.md",
                    "note_sha256": hashlib.sha256(note.read_bytes()).hexdigest(),
                    "claim_id": "price",
                },
            ],
        }],
    }
    _dump(workspace / "report-checks" / "report.evidence.yaml", evidence)
    return workspace, note, source, old, latest, metadata, evidence


def _write_note_and_evidence(workspace, note, metadata, evidence):
    note.write_text("---\n" + yaml.safe_dump(metadata, sort_keys=False) + "---\n\nPrice note.\n", encoding="utf-8")
    evidence["claims"][0]["evidence"][1]["note_sha256"] = hashlib.sha256(note.read_bytes()).hexdigest()
    _dump(workspace / "report-checks" / "report.evidence.yaml", evidence)


def test_pending_current_wiki_claim_fails_report_evidence(tmp_path):
    workspace, *_ = _case(tmp_path)
    result = validate_report_evidence(workspace, "report-checks/report.evidence.yaml")
    assert not result["ok"]
    assert result["status"] == "failed"
    assert result["errors"][0]["code"] == "EVIDENCE_MISMATCH"
    assert "pending review" in result["errors"][0]["message"]


def test_historical_claim_with_old_pinned_source_passes_and_reports_pending_state(tmp_path):
    workspace, note, _, _, _, metadata, evidence = _case(tmp_path)
    metadata["claims"][0]["status"] = "historical"
    _write_note_and_evidence(workspace, note, metadata, evidence)
    result = validate_report_evidence(workspace, "report-checks/report.evidence.yaml")
    assert result["ok"]
    wiki = result["claims"][0]["evidence"][1]
    assert wiki["claim_status"] == "historical"
    assert wiki["declared_claim_status"] == "historical"
    assert wiki["source_review_states"][0]["state"] == "pending_review"


def test_acknowledged_historical_support_downgrades_current_claim(tmp_path):
    workspace, note, source, old, latest, metadata, evidence = _case(tmp_path)
    metadata["source_reviews"] = [{
        "source_id": source["source_id"],
        "from_version": old["sha256"],
        "reviewed_against": latest["sha256"],
        "disposition": "historical",
        "actor": "human",
        "note_body_sha256": hashlib.sha256("\nPrice note.\n".encode("utf-8")).hexdigest(),
    }]
    _write_note_and_evidence(workspace, note, metadata, evidence)
    result = validate_report_evidence(workspace, "report-checks/report.evidence.yaml")
    assert result["ok"]
    wiki = result["claims"][0]["evidence"][1]
    assert wiki["claim_status"] == "historical"
    assert wiki["declared_claim_status"] == "current"
    assert wiki["source_review_states"][0]["state"] == "historical_acknowledged"


def test_historical_claim_with_latest_source_passes(tmp_path):
    workspace, note, source, _, latest, metadata, evidence = _case(tmp_path)
    metadata["sources"] = [reference(source, latest)]
    metadata["claims"][0]["status"] = "historical"
    entry = metadata["claims"][0]["evidence"][0]
    entry["version"] = latest["sha256"]
    entry["locator"]["quote"] = "Standard price is 140 USD."
    _write_note_and_evidence(workspace, note, metadata, evidence)
    result = validate_report_evidence(workspace, "report-checks/report.evidence.yaml")
    assert result["ok"]
    wiki = result["claims"][0]["evidence"][1]
    assert wiki["claim_status"] == "historical"
    assert wiki["source_review_states"][0]["state"] == "current"


def test_unrelated_valid_stale_reference_does_not_block_current_claim(tmp_path):
    workspace, note, source, old, latest, metadata, evidence = _case(tmp_path)
    metadata["sources"] = [reference(source, old), reference(source, latest)]
    entry = metadata["claims"][0]["evidence"][0]
    entry["version"] = latest["sha256"]
    entry["locator"]["quote"] = "Standard price is 140 USD."
    _write_note_and_evidence(workspace, note, metadata, evidence)
    result = validate_report_evidence(workspace, "report-checks/report.evidence.yaml")
    assert result["ok"]
    assert result["claims"][0]["evidence"][1]["claim_status"] == "current"


def test_unrelated_invalid_reference_fails_note_integrity_validation(tmp_path):
    workspace, note, source, _, latest, metadata, evidence = _case(tmp_path)
    metadata["sources"] = [
        {"id": "src-00000000000000000000000000000000", "version": "0" * 64},
        reference(source, latest),
    ]
    entry = metadata["claims"][0]["evidence"][0]
    entry["version"] = latest["sha256"]
    entry["locator"]["quote"] = "Standard price is 140 USD."
    _write_note_and_evidence(workspace, note, metadata, evidence)
    result = validate_report_evidence(workspace, "report-checks/report.evidence.yaml")
    assert not result["ok"]
    assert result["status"] == "error"
    assert "source reference is invalid" in result["errors"][0]["message"]


def test_mixed_current_and_acknowledged_historical_support_is_effectively_historical(tmp_path):
    workspace, note, source, old, latest, metadata, evidence = _case(tmp_path)
    metadata["sources"] = [reference(source, old), reference(source, latest)]
    metadata["claims"][0]["evidence"].append({
        "source_id": source["source_id"],
        "version": latest["sha256"],
        "locator": {"raw_heading": "## Price", "quote": "Standard price is 140 USD."},
    })
    metadata["source_reviews"] = [{
        "source_id": source["source_id"],
        "from_version": old["sha256"],
        "reviewed_against": latest["sha256"],
        "disposition": "historical",
        "actor": "human",
        "note_body_sha256": hashlib.sha256("\nPrice note.\n".encode("utf-8")).hexdigest(),
    }]
    _write_note_and_evidence(workspace, note, metadata, evidence)
    result = validate_report_evidence(workspace, "report-checks/report.evidence.yaml")
    assert result["ok"]
    wiki = result["claims"][0]["evidence"][1]
    assert wiki["claim_status"] == "historical"
    assert wiki["declared_claim_status"] == "current"
    assert [item["state"] for item in wiki["source_review_states"]] == [
        "historical_acknowledged", "current"
    ]
