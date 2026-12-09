"""Regression coverage for strict evidence table loading."""

import json

import pytest
import yaml

from wbo.cli import main
from wbo.ingest import ingest_source
from wbo.tabular import filter_text, table_view
from wbo.workspace import init_workspace


def _manifest(workspace, source, *, checks, options=None):
    options = options or {}
    manifest = {
        "schema_version": 1,
        "sources": {"s": {**source, **options}},
        "checks": [{**item, "source": "s"} for item in checks],
    }
    relative = "report-checks/quality.yaml"
    path = workspace / relative
    path.parent.mkdir(exist_ok=True)
    path.write_text(yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")
    return relative


def _registered_source(workspace, tmp_path, name, contents):
    original = tmp_path / name
    original.write_bytes(contents if isinstance(contents, bytes) else contents.encode("utf-8"))
    receipt = ingest_source(workspace, original)
    return {"source_id": receipt["source_id"], "version": receipt["source_sha256"]}


def _data_validate(workspace, relative, capsys):
    status = main(["data", "validate", relative, "-w", str(workspace)])
    return status, json.loads(capsys.readouterr().out)


def test_cli_counts_delimiter_only_csv_record_as_evidence(tmp_path, capsys):
    workspace = tmp_path / "workspace"
    init_workspace(workspace)
    source = _registered_source(workspace, tmp_path, "source.csv", "id,amount\nA,20\n,\n\n")
    manifest = _manifest(workspace, source, checks=[
        {"id": "id-present", "type": "not_null", "column": "id"},
        {"id": "expected-row-count", "type": "row_count", "max": 1},
    ])

    status, result = _data_validate(workspace, manifest, capsys)

    assert status == 1
    assert result["status"] == "failed"
    assert [item["actual"]["row_count"] for item in result["checks"]] == [2, 2]
    assert result["checks"][0]["actual"]["invalid_count"] == 1


def test_cli_rejects_malformed_csv_as_configuration_error(tmp_path, capsys):
    workspace = tmp_path / "workspace"
    init_workspace(workspace)
    source = _registered_source(workspace, tmp_path, "broken.csv", 'id,amount\nA,"unterminated\n')
    manifest = _manifest(workspace, source, checks=[
        {"id": "row-count", "type": "row_count", "min": 1},
    ])

    status, result = _data_validate(workspace, manifest, capsys)

    assert status == 2
    assert result["status"] == "error"
    assert result["errors"][0]["code"] == "INVALID_DATA_QUALITY_MANIFEST"
    assert "Malformed delimited source" in result["errors"][0]["message"]


def test_cli_rejects_nonblank_xlsx_cells_without_headers(tmp_path, capsys):
    openpyxl = pytest.importorskip("openpyxl")
    workspace = tmp_path / "workspace"
    init_workspace(workspace)
    original = tmp_path / "source.xlsx"
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Data"
    sheet["A1"] = "id"
    sheet["A2"] = "A"
    sheet["B2"] = "unlabelled"
    workbook.save(original)
    source = ingest_source(workspace, original)
    manifest = _manifest(
        workspace,
        {"source_id": source["source_id"], "version": source["source_sha256"]},
        options={"sheet": "Data"},
        checks=[{"id": "row-count", "type": "row_count", "min": 1}],
    )

    status, result = _data_validate(workspace, manifest, capsys)

    assert status == 2
    assert "Data!B2" in result["errors"][0]["message"]


def test_equivalent_codec_aliases_share_table_view_and_still_read(tmp_path, capsys):
    workspace = tmp_path / "workspace"
    init_workspace(workspace)
    source = _registered_source(workspace, tmp_path, "source.csv", b"\xef\xbb\xbfid\nA\n")
    manifest = _manifest(
        workspace,
        source,
        options={"encoding": "UTF_8_SIG"},
        checks=[{"id": "row-count", "type": "row_count", "min": 1}],
    )

    status, result = _data_validate(workspace, manifest, capsys)

    assert status == 0
    assert result["sources"]["s"]["table_view"]["encoding"] == "utf-8-sig"
    path = workspace / result["sources"]["s"]["path"]
    assert table_view(path, {"encoding": "utf-8-sig"}) == table_view(path, {"encoding": "UTF_8_SIG"})


def test_long_numeric_yaml_identifiers_remain_exact_in_cli_quality_rules(tmp_path, capsys):
    workspace = tmp_path / "workspace"
    init_workspace(workspace)
    actual = 10000000000000000000000000000
    requested = 10000000000000000000000000001
    source = _registered_source(workspace, tmp_path, "ids.csv", f"id\n{actual}\n")
    manifest = _manifest(workspace, source, checks=[
        {"id": "allowed", "type": "allowed_values", "column": "id", "values": [requested]},
        {"id": "expected", "type": "required_partitions", "columns": ["id"], "values": [[requested]]},
    ])

    status, result = _data_validate(workspace, manifest, capsys)

    assert status == 1
    assert [item["status"] for item in result["checks"]] == ["failed", "failed"]
    assert filter_text(requested) == str(requested)
