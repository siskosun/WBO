"""All fixtures are synthetic; no company data is included."""
import hashlib
import json
from pathlib import Path

import pytest
import yaml

from wbo.cli import main
from wbo.data_quality import _evaluate, validate_data_quality
from wbo.ingest import ingest_source
from wbo.query_receipt import create_query_receipt
from wbo.source_registry import find_source, find_version, load_registry, reference
from wbo.workspace import init_workspace
from wbo.report_evidence import validate_report_evidence
from wbo.runs import start_run, record_step, finish_run, show_run, next_run_step


def dump(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(obj, allow_unicode=True, sort_keys=False), encoding="utf-8")


def check(rule, **kwargs):
    return {"id": "c1", "source": "s", "type": rule, **kwargs}


HEADERS = ["period", "platform", "amount", "id", "day"]
ROWS = [
    {"period": "2026-01", "platform": "ios", "amount": "10.5", "id": "1", "day": "2026-01-30"},
    {"period": "2026-01", "platform": "android", "amount": "20", "id": "2", "day": "2026-01-31"},
]


@pytest.mark.parametrize("rule,options,expected", [
    ("required_columns", {"columns": ["id", "amount"]}, True),
    ("required_columns", {"columns": ["missing"]}, False),
    ("column_type", {"column": "amount", "expected_type": "decimal"}, True),
    ("column_type", {"column": "amount", "expected_type": "integer"}, False),
    ("column_type", {"column": "id", "expected_type": "integer"}, True),
    ("column_type", {"column": "day", "expected_type": "date"}, True),
    ("column_type", {"column": "day", "expected_type": "datetime"}, False),
    ("not_null", {"column": "id"}, True),
    ("unique_by", {"columns": ["id"]}, True),
    ("unique_by", {"columns": ["period"]}, False),
    ("allowed_values", {"column": "platform", "values": ["ios", "android"]}, True),
    ("allowed_values", {"column": "platform", "values": ["ios"]}, False),
    ("range", {"column": "amount", "min": "10.5", "max": "20"}, True),
    ("range", {"column": "amount", "min": "10.6"}, False),
    ("row_count", {"min": 2, "max": 2}, True),
    ("row_count", {"min": 3}, False),
    ("required_partitions", {"columns": ["period", "platform"], "values": [["2026-01", "ios"], ["2026-01", "android"]]}, True),
    ("required_partitions", {"columns": ["period", "platform"], "values": [["2026-02", "ios"]]}, False),
    ("max_date", {"column": "day", "min_date": "2026-01-31"}, True),
    ("max_date", {"column": "day", "min_date": "2026-02-01"}, False),
])
def test_declared_rules(rule, options, expected):
    passed, _ = _evaluate(check(rule, **options), HEADERS, ROWS)
    assert passed is expected


@pytest.mark.parametrize("rule,options", [
    ("row_count", {}),
    ("row_count", {"min": True}),
    ("row_count", {"min": 3, "max": 2}),
    ("range", {"column": "amount", "min": "NaN"}),
    ("range", {"column": "amount", "min": 4, "max": 3}),
    ("column_type", {"column": "amount", "expected_type": "magic"}),
    ("required_partitions", {"columns": ["period", "platform"], "values": [["2026-01"]]}),
    ("required_partitions", {"columns": ["period"], "values": []}),
    ("max_date", {"column": "day", "min_date": "2026-02-30"}),
    ("not_null", {"column": "id", "unexpected": True}),
])
def test_invalid_contract_fails_closed(rule, options):
    with pytest.raises(ValueError):
        _evaluate(check(rule, **options), HEADERS, ROWS)


def test_bad_rows_and_empty_selection():
    bad = [dict(ROWS[0], amount="NaN", day="2026-02-30", id=" ")]
    for rule, options in [
        ("column_type", {"column": "amount", "expected_type": "decimal"}),
        ("not_null", {"column": "id"}),
        ("unique_by", {"columns": ["id"]}),
        ("range", {"column": "amount", "min": 0}),
        ("max_date", {"column": "day", "min_date": "2026-01-01"}),
    ]:
        passed, details = _evaluate(check(rule, **options), HEADERS, bad)
        assert not passed
        assert details["sample_data_row_indices"] == [1]
    assert not _evaluate(check("not_null", column="id"), HEADERS, [])[0]


@pytest.fixture
def case(tmp_path):
    workspace = tmp_path / "ws"
    init_workspace(workspace)
    original = tmp_path / "synthetic.csv"
    original.write_text("channel,spend\nexample,100\n", encoding="utf-8")
    ingested = ingest_source(workspace, original)
    source = {"source_id": ingested["source_id"], "version": ingested["source_sha256"]}
    report = workspace / "outputs/report.md"
    report.write_text("# Example\n\nSpend: 100 USD\n\nExample conclusion.\n", encoding="utf-8")
    numeric = {"schema_version": 1, "report": {"path": "outputs/report.md"},
               "sources": {"s": source}, "checks": [
                   {"id": "spend", "target": {"anchor": "Spend: "}, "unit": "USD", "decimals": 0,
                    "inputs": {"v": {"source": "s", "column": "spend", "aggregation": "sum",
                                     "expected_rows": 1}}, "formula": "v"}]}
    quality = {"schema_version": 1, "sources": {"s": source}, "checks": [
        check("required_columns", columns=["channel", "spend"]),
        {**check("column_type", column="spend", expected_type="decimal"), "id": "decimal"},
        {**check("row_count", min=1), "id": "rows"}]}
    evidence = {"schema_version": 1, "report": {"path": "outputs/report.md"},
                "numeric_manifest": "report-checks/report.numeric.yaml",
                "claims": [{"id": "conclusion", "statement": "Example conclusion.",
                            "target": {"block_text": "Example conclusion."},
                            "evidence": [{"type": "numeric_check", "check_id": "spend"}]}]}
    dump(workspace / "report-checks/report.numeric.yaml", numeric)
    dump(workspace / "report-checks/report.quality.yaml", quality)
    dump(workspace / "report-checks/report.evidence.yaml", evidence)
    return workspace, source, quality, evidence


def test_quality_cli_and_hash_binding(case, capsys):
    workspace, source, quality, _ = case
    path = "report-checks/report.quality.yaml"
    assert main(["data", "validate", path, "-w", str(workspace)]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] and payload["status"] == "passed"
    assert payload["sources"]["s"]["evidence_level"] == "wbo_integrity_verified"
    quality["checks"][-1]["min"] = 2
    dump(workspace / path, quality)
    assert main(["data", "validate", path, "-w", str(workspace)]) == 1
    assert json.loads(capsys.readouterr().out)["errors"][0]["code"] == "QUALITY_CHECK_FAILED"
    quality["checks"][-1]["min"] = True
    dump(workspace / path, quality)
    assert main(["data", "validate", path, "-w", str(workspace)]) == 2
    assert json.loads(capsys.readouterr().out)["status"] == "error"
    quality["checks"][-1]["min"] = 1
    dump(workspace / path, quality)
    record = find_version(find_source(load_registry(workspace), source["source_id"]), source["version"])
    (workspace / record["original_path"]).write_text("changed\n", encoding="utf-8")
    assert not validate_data_quality(workspace, path)["ok"]


def test_query_receipt_does_not_accept_claimed_evidence_level(case, capsys):
    workspace, source, _, _ = case
    sql = workspace / "materials/query.sql"
    sql.write_text("SELECT 100 AS spend;", encoding="utf-8")
    path = "report-checks/query.receipt.yaml"
    manifest = {"schema_version": 1, "query": {"sql_path": "materials/query.sql",
                "job_id": "self-reported", "extracted_at": "2026-01-31T00:00:00Z"}, "result": source}
    dump(workspace / path, manifest)
    verdict = create_query_receipt(workspace, path)
    assert verdict["ok"] and not verdict["external_execution_verified"]
    assert verdict["execution_metadata"]["evidence_level"] == "agent_reported"
    assert not verdict["sql"]["pinned"]
    manifest["query"]["sql_sha256"] = verdict["sql"]["sha256"]
    dump(workspace / path, manifest)
    assert main(["data", "receipt", path, "--require-pin", "-w", str(workspace)]) == 0
    assert json.loads(capsys.readouterr().out)["sql"]["pinned"]
    sql.write_text("SELECT 200 AS spend;", encoding="utf-8")
    assert main(["data", "receipt", path, "--require-pin", "-w", str(workspace)]) == 1
    assert json.loads(capsys.readouterr().out)["errors"][0]["code"] == "SQL_HASH_MISMATCH"
    manifest["query"]["sql_sha256"] = hashlib.sha256(sql.read_bytes()).hexdigest()
    manifest["query"]["evidence_level"] = "external_execution_verified"
    dump(workspace / path, manifest)
    assert not create_query_receipt(workspace, path)["ok"]


def test_report_claims_source_and_wiki_links(case, capsys):
    workspace, source, _, evidence = case
    record = find_source(load_registry(workspace), source["source_id"])
    version = find_version(record, source["version"])
    locator = {"quote": "example"}
    link = {"type": "source", **source, "locator": locator}
    note = workspace / "wiki/concepts/synthetic.md"
    metadata = {"title": "Synthetic", "sources": [reference(record, version)], "claims": [
        {"id": "example-claim", "statement": "Example source claim.", "status": "current",
         "recorded_at": "2026-01-31", "evidence": [{**source, "locator": locator}]}]}
    note.write_text("---\n" + yaml.safe_dump(metadata) + "---\n\nExample.\n", encoding="utf-8")
    evidence["claims"][0]["evidence"].extend([link, {
        "type": "wiki_claim", "note_path": "wiki/concepts/synthetic.md",
        "note_sha256": hashlib.sha256(note.read_bytes()).hexdigest(), "claim_id": "example-claim"}])
    path = "report-checks/report.evidence.yaml"
    dump(workspace / path, evidence)
    assert main(["report", "evidence-validate", path, "-w", str(workspace)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["claims"][0]["semantic_correctness"] == "not_assessed"
    assert len(result["claims"][0]["evidence"]) == 3
    evidence["claims"][0]["evidence"][1]["locator"]["quote"] = "a nonexistent quote"
    dump(workspace / path, evidence)
    assert not validate_report_evidence(workspace, path)["ok"]


@pytest.mark.parametrize("mode", ["hidden", "ambiguous", "wrong_statement", "wrong_check"])
def test_claim_location_or_link_failure(case, mode):
    workspace, _, _, evidence = case
    path = "report-checks/report.evidence.yaml"
    report = workspace / "outputs/report.md"
    if mode == "hidden":
        report.write_text("---\nnote: Example conclusion.\n---\n\nSpend: 100 USD\n\n"
                          + chr(96) * 3 + "\nExample conclusion.\n" + chr(96) * 3 + "\n", encoding="utf-8")
    elif mode == "ambiguous":
        report.write_text("Spend: 100 USD\n\nExample conclusion.\n\nExample conclusion.\n", encoding="utf-8")
    elif mode == "wrong_statement":
        evidence["claims"][0]["statement"] = "Unrelated statement."
    else:
        evidence["claims"][0]["evidence"][0]["check_id"] = "absent"
    dump(workspace / path, evidence)
    assert not validate_report_evidence(workspace, path)["ok"]


def test_joint_gate_distinguishes_two_valid_worksheets(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    workspace = tmp_path / "ws"
    init_workspace(workspace)
    original = tmp_path / "synthetic.xlsx"
    book = openpyxl.Workbook()
    for sheet in (book.active, book.create_sheet("Other")):
        sheet.append(["spend"])
        sheet.append([100])
    book.active.title = "Main"
    book.save(original)
    book.close()
    ingested = ingest_source(workspace, original)
    source = {"source_id": ingested["source_id"], "version": ingested["source_sha256"]}
    dump(workspace / "workflows/joint.yaml", {"id": "joint", "name": "Joint",
         "version": "1.0.0", "description": "Synthetic workbook-view mismatch regression",
         "steps": [{"id": "deliver", "type": "output", "path": "outputs/report.md",
         "require_numeric_check": True, "require_data_quality_check": True,
         "data_quality_manifest": "outputs/report.quality.yaml"}]})
    run = start_run(workspace, "joint.yaml")
    report = run["resolved_outputs"]["deliver"]
    out = workspace / report
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("Spend: 100 USD\n", encoding="utf-8")
    record_step(workspace, run["run_id"], "deliver", "started")
    record_step(workspace, run["run_id"], "deliver", "completed")
    numeric = run["resolved_numeric_manifests"]["deliver"]
    quality = run["resolved_data_quality_manifests"]["deliver"]
    dump(workspace / numeric, {"schema_version": 1, "report": {"path": report},
         "sources": {"s": {**source, "sheet": "Main"}}, "checks": [
         {"id": "spend", "target": {"anchor": "Spend: "}, "unit": "USD", "decimals": 0,
          "inputs": {"v": {"source": "s", "column": "spend", "aggregation": "sum"}}, "formula": "v"}]})
    contract = {"schema_version": 1, "sources": {"s": {**source, "sheet": "Other"}},
                "checks": [check("row_count", min=1)]}
    dump(workspace / quality, contract)
    assert validate_data_quality(workspace, quality)["ok"]
    with pytest.raises(ValueError, match="identical registered source versions and table views"):
        finish_run(workspace, run["run_id"], "completed")
    assert show_run(workspace, run["run_id"])["status"] == "running"
    contract["sources"]["s"]["sheet"] = "Main"
    dump(workspace / quality, contract)
    # Declaring a table is not enough if the numeric calculation only uses a literal.
    numeric_file = workspace / numeric
    numeric_data = yaml.safe_load(numeric_file.read_text(encoding="utf-8"))
    original_inputs = numeric_data["checks"][0]["inputs"]
    numeric_data["checks"][0]["inputs"] = {"v": {"value": "100"}}
    dump(numeric_file, numeric_data)
    assert validate_data_quality(workspace, quality)["ok"]
    from wbo.report_numeric import validate_report_manifest
    assert validate_report_manifest(workspace, numeric)["ok"]
    with pytest.raises(ValueError, match="Every declared numeric source must be used"):
        finish_run(workspace, run["run_id"], "completed")
    numeric_data["checks"][0]["inputs"] = original_inputs
    dump(numeric_file, numeric_data)
    assert finish_run(workspace, run["run_id"], "completed")["status"] == "completed"


def test_distinct_output_archives_survive_case_insensitive_filesystems(case, monkeypatch):
    from wbo import runs

    workspace, source, quality, evidence = case
    labels = {"Summary": "executive", "summary": "operations"}
    steps = [{"id": sid, "type": "output", "path": f"outputs/{label}.md", "require_numeric_check": True,
              "require_data_quality_check": True, "data_quality_manifest": f"outputs/{label}.quality.yaml",
              "require_query_receipts": True, "require_evidence_check": True,
              "evidence_manifest": f"outputs/{label}.evidence.yaml"} for sid, label in labels.items()]
    dump(workspace / "workflows/pair.yaml", {"id": "pair", "name": "Pair", "version": "1",
         "description": "Verify two independently named reports", "steps": steps})
    run = start_run(workspace, "pair.yaml")
    rid = run["run_id"]
    sql = workspace / "materials/query.sql"
    sql.write_text("SELECT spend FROM synthetic", encoding="utf-8")
    sql_sha = hashlib.sha256(sql.read_bytes()).hexdigest()
    numeric = yaml.safe_load((workspace / "report-checks/report.numeric.yaml").read_text(encoding="utf-8"))
    for sid, label in labels.items():
        report = run["resolved_outputs"][sid]
        dest = workspace / report
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(f"Spend: 100 USD\n\nExample conclusion.\n{label}\n", encoding="utf-8")
        numeric_path = run["resolved_numeric_manifests"][sid]
        dump(workspace / numeric_path, {**numeric, "report": {"path": report}})
        query = f"outputs/runs/{rid}/{label}.receipt.yaml"
        dump(workspace / query, {"schema_version": 1, "query": {"sql_path": "materials/query.sql",
             "sql_sha256": sql_sha, "job_id": label}, "result": source})
        dump(workspace / run["resolved_data_quality_manifests"][sid], {
             **quality, "sources": {"s": {**source, "query_receipt": query}}})
        dump(workspace / run["resolved_evidence_manifests"][sid], {
             **evidence, "report": {"path": report}, "numeric_manifest": numeric_path})
        record_step(workspace, rid, sid, "started")
        record_step(workspace, rid, sid, "completed")
    first = workspace / run["resolved_outputs"]["Summary"]
    original_bytes = first.read_bytes()
    validate_numeric = runs.validate_report_manifest

    def save_earlier_report(*args, **kwargs):
        if kwargs["expected_report_path"] == run["resolved_outputs"]["summary"]:
            first.write_text("A different edition was saved during verification.", encoding="utf-8")
        return validate_numeric(*args, **kwargs)

    with monkeypatch.context() as changes:
        changes.setattr(runs, "validate_report_manifest", save_earlier_report)
        with pytest.raises(ValueError, match="changed during delivery verification"):
            finish_run(workspace, rid, "completed")
    assert show_run(workspace, rid)["status"] == "running"
    assert not list((workspace / ".wbo" / "runs" / rid).glob("verified-*"))
    first.write_bytes(original_bytes)
    done = finish_run(workspace, rid, "completed")
    paths = set()
    for sid in labels:
        checks = done["delivery_verifications"][sid]
        for entry in (done["numeric_verifications"][sid], checks["data_quality"], checks["evidence"],
                      checks["data_quality"]["query_receipts"]["s"]):
            path = entry["manifest_snapshot_path"]
            assert path.casefold() not in paths
            paths.add(path.casefold())
            assert hashlib.sha256((workspace / path).read_bytes()).hexdigest() == entry["manifest_sha256"]
    assert len(paths) == 8


@pytest.mark.parametrize("locator", [{"quote": None}, {"raw_heading": None},
                                     {"raw_heading": None, "quote": "example"}])
def test_null_locator_values_cannot_satisfy_a_report_claim(case, locator, capsys):
    workspace, source, _, evidence = case
    evidence["claims"][0]["evidence"] = [{"type": "source", **source, "locator": locator}]
    path = "report-checks/report.evidence.yaml"
    dump(workspace / path, evidence)
    assert main(["report", "evidence-validate", path, "-w", str(workspace)]) == 2
    assert not json.loads(capsys.readouterr().out)["ok"]


@pytest.mark.parametrize("edited_before_checks", [False, True])
def test_rejected_report_can_be_corrected_in_place_with_audited_retry(case, edited_before_checks):
    workspace, _, _, _ = case
    steps = [{"id": "collect", "type": "agent_task", "instruction": "Collect the inputs"},
             {"id": "report", "type": "output", "path": "outputs/report.md", "require_numeric_check": True},
             {"id": "check", "type": "agent_task", "instruction": "Check this edition of the report"}]
    dump(workspace / "workflows/retry.yaml", {"id": "retry", "name": "Retry", "version": "1",
         "description": "Correct only a rejected report and its dependants", "steps": steps})
    run = start_run(workspace, "retry.yaml")
    rid = run["run_id"]
    path = workspace / run["resolved_outputs"]["report"]
    path.parent.mkdir(parents=True)
    path.write_text("Spend: 110 USD\n", encoding="utf-8")
    numeric = yaml.safe_load((workspace / "report-checks/report.numeric.yaml").read_text(encoding="utf-8"))
    numeric["report"]["path"] = run["resolved_outputs"]["report"]
    dump(workspace / run["resolved_numeric_manifests"]["report"], numeric)
    recorded = {}
    for step in steps:
        sid = step["id"]
        record_step(workspace, rid, sid, "started")
        recorded[sid] = record_step(workspace, rid, sid, "completed")
    with pytest.raises(ValueError, match="terminal"):
        record_step(workspace, rid, "report", "started")
    if edited_before_checks:
        # Older clients left no rejection event when finish failed.
        path.write_text("Spend: 100 USD\n", encoding="utf-8")
    for _ in range(2):
        with pytest.raises(ValueError, match="changed since completion" if edited_before_checks else "Value mismatch"):
            finish_run(workspace, rid, "completed")
    assert next_run_step(workspace, rid)["retryable_outputs"] == ["report"]
    assert not list((workspace / ".wbo" / "runs" / rid).glob("verified-*"))
    assert sum(e["event"] == "output_check_rejected" for e in show_run(workspace, rid)["events"]) == 1
    path.write_text("Spend: 100 USD\n", encoding="utf-8")
    with pytest.raises(ValueError, match="changed since completion"):
        finish_run(workspace, rid, "completed")
    started = record_step(workspace, rid, "report", "started")
    assert started["retry_of"] == recorded["report"]["event_sha256"]
    assert started["invalidated_steps"] == ["check"]
    record_step(workspace, rid, "report", "completed")
    assert next_run_step(workspace, rid)["step_id"] == "check"
    with pytest.raises(ValueError, match="unfinished steps: check"):
        finish_run(workspace, rid, "completed")
    record_step(workspace, rid, "check", "started")
    record_step(workspace, rid, "check", "completed")
    done = finish_run(workspace, rid, "completed")
    assert done["numeric_verifications"]["report"]["report_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    events = show_run(workspace, rid)["events"]
    assert recorded["report"] in events and sum(e.get("step_id") == "collect" for e in events) == 2
    with pytest.raises(ValueError, match="already finished"):
        record_step(workspace, rid, "report", "started")
