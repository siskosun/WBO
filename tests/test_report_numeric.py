import hashlib

import pytest
import yaml

from wbo.report_numeric import validate_report_manifest


def _workspace(tmp_path, report_text="8月钓钓乐净收入：30.3 万元", expected_rows=2, pin=True):
    root = tmp_path / "workspace"
    (root / "materials").mkdir(parents=True)
    (root / "outputs").mkdir()
    source = root / "materials" / "revenue.csv"
    source.write_text(
        "game,month,currency,amount\n"
        "钓钓乐,2026-08,钻石,10.2\n"
        "钓钓乐,2026-08,钻石,20.1\n"
        "钓钓乐,2026-08,金币,999\n"
        "其他游戏,2026-08,钻石,888\n",
        encoding="utf-8",
    )
    report = root / "outputs" / "report.md"
    report.write_text("# 收入报告\n\n" + report_text + "\n", encoding="utf-8")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    manifest = {
        "schema_version": 1,
        "report": {"path": "outputs/report.md"},
        "sources": {"revenue": {"path": "materials/revenue.csv"}},
        "checks": [{
            "id": "august_dia_revenue",
            "target": {"anchor": "8月钓钓乐净收入："},
            "unit": "万元",
            "inputs": {"amount": {
                "source": "revenue", "column": "amount",
                "filters": {"game": "钓钓乐", "month": "2026-08", "currency": "钻石"},
                "aggregation": "sum", "expected_rows": expected_rows,
            }},
            "formula": "amount",
            "decimals": 1,
        }],
    }
    if pin:
        manifest["sources"]["revenue"]["sha256"] = digest
    manifest_path = root / "outputs" / "report.numeric.yaml"
    manifest_path.write_text(yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return root, manifest_path, source, manifest


def test_numeric_report_check_passes_and_records_lineage(tmp_path):
    root, manifest, _, _ = _workspace(tmp_path)
    result = validate_report_manifest(root, manifest.relative_to(root))
    assert result["ok"], result["errors"]
    assert result["summary"] == {"total": 1, "passed": 1, "failed": 0, "errors": 0}
    check = result["checks"][0]
    assert check["actual"] == "30.3"
    assert check["expected_rounded"] == "30.3"
    assert check["inputs"]["amount"]["matched_rows"] == 2
    assert check["inputs"]["amount"]["sha256"]
    assert result["report"]["sha256"]


def test_numeric_report_check_detects_manual_transcription_error(tmp_path):
    root, manifest, _, _ = _workspace(tmp_path, report_text="8月钓钓乐净收入：33.0 万元")
    result = validate_report_manifest(root, manifest.relative_to(root))
    assert not result["ok"]
    assert result["checks"][0]["status"] == "failed"
    assert "Value mismatch" in result["errors"][0]


def test_numeric_report_check_detects_missing_rows_and_wrong_dimensions(tmp_path):
    root, manifest, _, data = _workspace(tmp_path)
    data["checks"][0]["inputs"]["amount"]["filters"]["currency"] = "不存在的币种"
    manifest.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    result = validate_report_manifest(root, manifest.relative_to(root))
    assert not result["ok"]
    assert "matched no rows" in result["errors"][0]


def test_numeric_report_check_detects_unexpected_row_count(tmp_path):
    root, manifest, _, _ = _workspace(tmp_path, expected_rows=3)
    result = validate_report_manifest(root, manifest.relative_to(root))
    assert not result["ok"]
    assert "matched 2 rows; expected_rows=3" in result["errors"][0]


def test_numeric_report_check_detects_changed_pinned_source(tmp_path):
    root, manifest, source, _ = _workspace(tmp_path)
    source.write_text(source.read_text(encoding="utf-8") + "钓钓乐,2026-08,钻石,1\n", encoding="utf-8")
    result = validate_report_manifest(root, manifest.relative_to(root))
    assert not result["ok"]
    assert any("Source hash mismatch" in error for error in result["errors"])


def test_numeric_report_check_rejects_ambiguous_anchor(tmp_path):
    root, manifest, _, _ = _workspace(
        tmp_path,
        report_text="8月钓钓乐净收入：30.3 万元\n8月钓钓乐净收入：30.3 万元",
    )
    result = validate_report_manifest(root, manifest.relative_to(root))
    assert not result["ok"]
    assert any("matched 2 times" in error for error in result["errors"])


def test_numeric_report_check_requires_number_index_when_anchor_has_multiple_numbers(tmp_path):
    root, manifest, _, data = _workspace(tmp_path, report_text="8月钓钓乐净收入：30.3 万元，同比 5%")
    result = validate_report_manifest(root, manifest.relative_to(root))
    assert not result["ok"]
    assert any("set number_index explicitly" in error for error in result["errors"])
    data["checks"][0]["target"]["number_index"] = 0
    manifest.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    result = validate_report_manifest(root, manifest.relative_to(root))
    assert result["ok"], result["errors"]


def test_numeric_report_check_rejects_unit_mismatch(tmp_path):
    root, manifest, _, data = _workspace(tmp_path, report_text="8月钓钓乐净收入：30.3 金币")
    manifest.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    result = validate_report_manifest(root, manifest.relative_to(root))
    assert not result["ok"]
    assert any("Report unit mismatch" in error for error in result["errors"])


def test_numeric_report_check_rejects_unsafe_formula(tmp_path):
    root, manifest, _, data = _workspace(tmp_path)
    data["checks"][0]["formula"] = "__import__('os').system('echo unsafe')"
    manifest.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    result = validate_report_manifest(root, manifest.relative_to(root))
    assert not result["ok"]
    assert any("Formula references undefined inputs" in error or "Formula supports only" in error for error in result["errors"])


def test_unpinned_source_is_warned_but_still_checked(tmp_path):
    root, manifest, _, _ = _workspace(tmp_path, pin=False)
    result = validate_report_manifest(root, manifest.relative_to(root))
    assert result["ok"], result["errors"]
    assert any("not SHA-256 pinned" in warning for warning in result["warnings"])


def test_report_path_cannot_escape_workspace(tmp_path):
    root, manifest, _, data = _workspace(tmp_path)
    data["report"]["path"] = "../outside.md"
    manifest.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    result = validate_report_manifest(root, manifest.relative_to(root))
    assert not result["ok"]
    assert any("escapes allowed directory" in error for error in result["errors"])


def test_excel_source_and_docx_report_are_supported(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    docx = pytest.importorskip("docx")

    root = tmp_path / "workspace"
    (root / "materials").mkdir(parents=True)
    (root / "outputs").mkdir()
    source = root / "materials" / "metrics.xlsx"
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Metrics"
    sheet.append(["metric", "period", "value"])
    sheet.append(["spend", "2026-08", 200])
    sheet.append(["retained", "2026-08", 10])
    workbook.save(source)

    report = root / "outputs" / "report.docx"
    document = docx.Document()
    document.add_paragraph("2026年8月 D30 留存成本：20.00 元/人")
    document.save(report)

    manifest = {
        "schema_version": 1,
        "report": {"path": "outputs/report.docx"},
        "sources": {"metrics": {"path": "materials/metrics.xlsx", "sheet": "Metrics"}},
        "checks": [{
            "id": "d30_cost",
            "target": {"anchor": "D30 留存成本："},
            "unit": "元/人",
            "inputs": {
                "spend": {
                    "source": "metrics", "column": "value",
                    "filters": {"metric": "spend", "period": "2026-08"}, "aggregation": "sum",
                },
                "retained": {
                    "source": "metrics", "column": "value",
                    "filters": {"metric": "retained", "period": "2026-08"}, "aggregation": "sum",
                },
            },
            "formula": "spend / retained",
            "decimals": 2,
        }],
    }
    manifest_path = root / "outputs" / "report.numeric.yaml"
    manifest_path.write_text(yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False), encoding="utf-8")
    result = validate_report_manifest(root, manifest_path.relative_to(root))
    assert result["ok"], result["errors"]
    assert result["checks"][0]["expected_rounded"] == "20.00"
    assert result["checks"][0]["inputs"]["spend"]["matched_rows"] == 1


def test_numeric_report_check_requires_explicit_unit(tmp_path):
    root, manifest, _, data = _workspace(tmp_path)
    data["checks"][0].pop("unit")
    manifest.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    result = validate_report_manifest(root, manifest.relative_to(root))
    assert not result["ok"]
    assert any("must define an explicit non-empty unit" in error for error in result["errors"])


def test_workspace_validate_discovers_report_numeric_manifests(tmp_path):
    from wbo.validate import validate_workspace
    root, manifest, _, _ = _workspace(tmp_path)
    result = validate_workspace(root)
    assert result["ok"], result["errors"]
    assert not any(str(manifest.relative_to(root)) in item["path"] for item in result["errors"])


def test_numeric_report_check_requires_explicit_aggregation(tmp_path):
    root, manifest, _, data = _workspace(tmp_path)
    data["checks"][0]["inputs"]["amount"].pop("aggregation")
    manifest.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    result = validate_report_manifest(root, manifest.relative_to(root))
    assert not result["ok"]
    assert any("must explicitly define a supported aggregation" in error for error in result["errors"])


def test_numeric_report_check_requires_at_least_one_input(tmp_path):
    root, manifest, _, data = _workspace(tmp_path)
    data["checks"][0]["inputs"] = {}
    manifest.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    result = validate_report_manifest(root, manifest.relative_to(root))
    assert not result["ok"]
    assert any("non-empty inputs mapping" in error for error in result["errors"])


def test_docx_merged_cells_are_deduplicated(tmp_path):
    docx = pytest.importorskip("docx")
    root, manifest, _, data = _workspace(tmp_path)
    report_docx = root / "outputs" / "merged.docx"
    document = docx.Document()
    table = document.add_table(rows=2, cols=3)
    merged = table.cell(0, 0).merge(table.cell(0, 2))
    merged.text = "8月钓钓乐净收入：30.3 万元"
    table.cell(1, 0).text = "备注"
    document.save(report_docx)

    data["report"] = {"path": "outputs/merged.docx"}
    manifest.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    result = validate_report_manifest(root, manifest.relative_to(root))
    assert result["ok"], result["errors"]


def test_delivery_mode_rejects_unpinned_sources_and_wrong_target_report(tmp_path):
    root, manifest, _, _ = _workspace(tmp_path, pin=False)
    unpinned = validate_report_manifest(root, manifest.relative_to(root), require_pinned_sources=True)
    assert not unpinned["ok"]
    assert any("version-pinned" in err for err in unpinned["errors"])

    (root / "outputs" / "other.md").write_text("# Other\n", encoding="utf-8")
    wrong_target = validate_report_manifest(
        root, manifest.relative_to(root), expected_report_path="outputs/other.md"
    )
    assert not wrong_target["ok"]
    assert any("does not match expected deliverable" in err for err in wrong_target["errors"])


def test_registry_source_binding_and_stale_review_detection(tmp_path):
    from wbo.ingest import ingest_source
    from wbo.review import list_reviews
    from wbo.validate import validate_workspace
    from wbo.workspace import init_workspace

    root = tmp_path / "workspace"
    init_workspace(root)
    csv_v1 = tmp_path / "spend.csv"
    csv_v1.write_text("channel,spend\ndouyin,120\n", encoding="utf-8")
    r1 = ingest_source(root, csv_v1)

    report = root / "outputs" / "ads.md"
    report.write_text("# 买量报告\n\n抖音消耗：120 元\n", encoding="utf-8")
    manifest_data = {
        "schema_version": 1,
        "report": {"path": "outputs/ads.md"},
        "sources": {
            "ads": {
                "source_id": r1["source_id"],
                "version": r1["source_sha256"],
            }
        },
        "checks": [{
            "id": "douyin_spend",
            "target": {"anchor": "抖音消耗："},
            "unit": "元",
            "inputs": {
                "spend": {
                    "source": "ads",
                    "column": "spend",
                    "filters": {"channel": "douyin"},
                    "aggregation": "sum",
                    "expected_rows": 1,
                }
            },
            "formula": "spend",
            "decimals": 0,
        }],
    }
    manifest_path = root / "report-checks" / "ads.numeric.yaml"
    manifest_path.write_text(yaml.safe_dump(manifest_data, allow_unicode=True, sort_keys=False), encoding="utf-8")

    res = validate_report_manifest(root, "report-checks/ads.numeric.yaml", require_pinned_sources=True)
    assert res["ok"], res["errors"]
    assert res["sources"]["ads"]["registry_source_id"] == r1["source_id"]
    assert res["sources"]["ads"]["pinned"] is True
    assert list_reviews(root)["summary"]["stale_report_checks"] == 0

    csv_v2 = tmp_path / "spend_v2.csv"
    csv_v2.write_text("channel,spend\ndouyin,150\n", encoding="utf-8")
    r2 = ingest_source(root, csv_v2, version_of=r1["source_id"])

    # Immutable v1 check still passes, while review & validate warn about newer v2
    assert validate_report_manifest(root, "report-checks/ads.numeric.yaml", require_pinned_sources=True)["ok"]
    reviews = list_reviews(root)
    assert reviews["summary"]["stale_report_checks"] == 1
    assert reviews["stale_report_checks"][0]["latest_version"] == r2["source_sha256"]
    ws_val = validate_workspace(root)
    assert ws_val["ok"], ws_val["errors"]
    assert any("older source version" in w["message"] for w in ws_val["warnings"])


def test_formula_long_decimal_literal_avoids_float_precision_loss(tmp_path):
    root, manifest, _, data = _workspace(tmp_path, report_text="高精度校验值：1 元")
    data["checks"][0]["target"]["anchor"] = "高精度校验值："
    data["checks"][0]["unit"] = "元"
    data["checks"][0]["decimals"] = 0
    data["checks"][0]["formula"] = "(amount - amount + 0.100000000000000000001 - 0.1) * 1000000000000000000000"
    manifest.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    result = validate_report_manifest(root, manifest.relative_to(root))
    assert result["ok"], result["errors"]
    assert result["checks"][0]["expected_rounded"] == "1"


@pytest.mark.parametrize("hidden_text", [
    "---\nsummary: >-\n  8月钓钓乐净收入：30.3 万元\n---\n",
    "<!-- 8月钓钓乐净收入：30.3 万元 -->\n",
    "<!--\n8月钓钓乐净收入：30.3 万元\n-->\n",
    "````markdown\n```\n8月钓钓乐净收入：30.3 万元\n````\n",
])
def test_markdown_numeric_check_ignores_hidden_anchors(tmp_path, hidden_text):
    root, manifest, _, _ = _workspace(tmp_path)
    report = root / "outputs/report.md"
    report.write_text(hidden_text + "\n可见收入：33.0 万元\n", encoding="utf-8")
    result = validate_report_manifest(root, manifest)
    assert not result["ok"]
    assert "Report anchor was not found" in result["errors"][0]


def test_markdown_numeric_check_preserves_visible_table_and_comment_neighbors(tmp_path):
    root, manifest, _, _ = _workspace(tmp_path)
    report = root / "outputs/report.md"
    report.write_text(
        "```html\n<!-- an unclosed comment in a code example\n```\n"
        "<!-- an old note: 8月钓钓乐净收入：99.9 万元 -->\n"
        "| 指标 | 数值 |\n| --- | --- |\n"
        "| 8月钓钓乐净收入： | <!-- hide this note -->30.3 万元 |\n",
        encoding="utf-8",
    )
    result = validate_report_manifest(root, manifest)
    assert result["ok"], result["errors"]
    assert result["checks"][0]["actual"] == "30.3"
