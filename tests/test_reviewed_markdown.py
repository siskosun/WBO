"""Regression coverage for Markdown evidence boundaries."""
import pytest
import yaml

from wbo.ingest import ingest_source
from wbo.notes import create_note
from wbo.report_evidence import validate_report_evidence
from wbo.report_numeric import validate_report_manifest
from wbo.report_text import extract_report_blocks
from wbo.validation_common import source_locator
from wbo.validate import validate_workspace
from wbo.workspace import init_workspace


def _dump(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


def _workspace(tmp_path, report_text):
    workspace = tmp_path / "workspace"
    init_workspace(workspace)
    source = tmp_path / "source.csv"
    source.write_text("name,amount\nexample,100\n", encoding="utf-8")
    recorded = ingest_source(workspace, source)
    source_ref = {"source_id": recorded["source_id"], "version": recorded["source_sha256"]}
    report = workspace / "outputs/report.md"
    report.write_text(report_text, encoding="utf-8")
    numeric = {"schema_version": 1, "report": {"path": "outputs/report.md"},
               "sources": {"source": source_ref}, "checks": [{
                   "id": "spend", "target": {"anchor": "Spend: "}, "unit": "USD", "decimals": 0,
                   "inputs": {"amount": {"source": "source", "column": "amount",
                                           "aggregation": "sum", "expected_rows": 1}}, "formula": "amount"}]}
    evidence = {"schema_version": 1, "report": {"path": "outputs/report.md"},
                "numeric_manifest": "report-checks/report.numeric.yaml", "claims": [{
                    "id": "conclusion", "statement": "Spend reconciled.",
                    "target": {"block_text": "Spend reconciled."},
                    "evidence": [{"type": "numeric_check", "check_id": "spend"}]}]}
    _dump(workspace / "report-checks/report.numeric.yaml", numeric)
    _dump(workspace / "report-checks/report.evidence.yaml", evidence)
    return workspace


def test_nested_fenced_code_is_not_visible_to_numeric_or_evidence_checks(tmp_path):
    workspace = _workspace(tmp_path, "# Report\n\nNo confirmed figures.\n\n> ```text\n> Spend: 100 USD\n> Spend reconciled.\n> ```\n")
    numeric = validate_report_manifest(workspace, "report-checks/report.numeric.yaml", require_pinned_sources=True)
    evidence = validate_report_evidence(workspace, "report-checks/report.evidence.yaml")
    assert not numeric["ok"]
    assert not evidence["ok"]


def test_unclosed_quoted_fence_recovers_following_prose(tmp_path):
    report = tmp_path / "report.md"
    report.write_text("> ```text\n> sample only\n\nSpend: 100 USD\n", encoding="utf-8")
    assert extract_report_blocks(report, {}) == ["Spend: 100 USD"]


def test_nested_marker_does_not_close_a_top_level_fence(tmp_path):
    report = tmp_path / "report.md"
    report.write_text(
        "```text\n> ```\n> Spend: 100 USD\n> ```\n```\nSpend reconciled.\n", encoding="utf-8")
    assert extract_report_blocks(report, {}) == ["Spend reconciled."]


def test_nested_fence_preserves_visible_container_text_and_following_content(tmp_path):
    report = tmp_path / "report.md"
    report.write_text(
        "> Visible context.\n\n- ```text\n  hidden value\n  ```\n\nSpend: 100 USD\n\nSpend reconciled.\n",
        encoding="utf-8",
    )
    blocks = extract_report_blocks(report, {})
    assert blocks == ["> Visible context.", "Spend: 100 USD", "Spend reconciled."]
    workspace = _workspace(tmp_path, report.read_text(encoding="utf-8"))
    assert validate_report_manifest(workspace, "report-checks/report.numeric.yaml", require_pinned_sources=True)["ok"]
    assert validate_report_evidence(workspace, "report-checks/report.evidence.yaml")["ok"]


def test_source_locator_scopes_quote_to_an_actual_heading_and_subheadings(tmp_path):
    workspace = tmp_path / "workspace"
    init_workspace(workspace)
    source = tmp_path / "source.md"
    source.write_text(
        "January is prose, not a heading.\n\n## January\nJanuary opening.\n\n### Detail\nAllowed here.\n"
        "\n## February\nCorrect quote is only here.\n\n```markdown\n## March\nCorrect quote is only here.\n```\n",
        encoding="utf-8",
    )
    recorded = ingest_source(workspace, source)
    reference = {"source_id": recorded["source_id"], "version": recorded["source_sha256"]}
    locator = {"raw_heading": "January", "quote": "Allowed here."}
    assert source_locator(workspace, **reference, locator=locator)["locator"] == locator

    with pytest.raises(ValueError, match="selected extraction section"):
        source_locator(workspace, **reference, locator={"raw_heading": "## January", "quote": "Correct quote is only here."})
    with pytest.raises(ValueError, match="actual Markdown heading"):
        source_locator(workspace, **reference, locator={"raw_heading": "March", "quote": "Correct quote is only here."})
    assert source_locator(workspace, **reference, locator={"quote": "## March"})["source_id"] == reference["source_id"]


def test_setext_heading_and_workspace_validation_share_locator_rules(tmp_path):
    workspace = tmp_path / "workspace"
    init_workspace(workspace)
    source = tmp_path / "source.md"
    source.write_text("January\n=======\nAllowed.\n\nFebruary\n========\nWrong section.\n", encoding="utf-8")
    recorded = ingest_source(workspace, source)
    reference = {"source_id": recorded["source_id"], "version": recorded["source_sha256"]}
    assert source_locator(workspace, **reference, locator={"raw_heading": "January", "quote": "Allowed."})

    note = create_note(workspace, "Setext evidence", source=recorded["material_path"])
    path = workspace / note["path"]
    metadata = yaml.safe_load(path.read_text(encoding="utf-8").split("---", 2)[1])
    metadata["claims"] = [{
        "id": "setext-claim", "statement": "Allowed.", "status": "current", "recorded_at": "2026-12-09",
        "evidence": [{**reference, "locator": {"raw_heading": "January", "quote": "Wrong section."}}],
    }]
    body = path.read_text(encoding="utf-8").split("---", 2)[2]
    path.write_text("---\n" + yaml.safe_dump(metadata, allow_unicode=True, sort_keys=False) + "---" + body,
                    encoding="utf-8")
    errors = validate_workspace(workspace)["errors"]
    assert any("locator.quote does not match the registered extraction snapshot" in item["message"] for item in errors)
    metadata["claims"][0]["evidence"][0]["locator"] = {"raw_heading": "January", "quote": None}
    path.write_text("---\n" + yaml.safe_dump(metadata) + "---" + body, encoding="utf-8")
    assert any("quote" in error["message"] for error in validate_workspace(workspace)["errors"])


def test_markdown_keeps_text_after_a_block_comment_on_the_same_line(tmp_path):
    path = tmp_path / "report.md"
    path.write_text("<!-- draft: 99 --> Spend: 100 USD\n", encoding="utf-8")
    assert [line.strip() for line in extract_report_blocks(path, {})] == ["Spend: 100 USD"]
