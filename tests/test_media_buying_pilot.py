import copy
import pytest
import yaml

from wbo.cli import main
from wbo.ingest import ingest_source
from wbo.report_numeric import validate_report_manifest
from wbo.runs import finish_run, record_step, start_run
from wbo.workspace import init_workspace


MEDIA_BUYING_METRICS = {
    "schema_version": 1,
    "metrics": [
        {
            "id": "canonical.media_spend_yuan",
            "title": "Media Spend (CNY)",
            "unit": "元",
            "approved_formula": "spend",
            "required_filters": ["period", "platform"],
            "inputs": {
                "spend": {
                    "allowed_aggregations": ["sum"],
                    "required_filter_values": {"metric": "media_spend"},
                }
            },
        },
        {
            "id": "ads.media_spend_wan",
            "title": "Media Spend (10k CNY)",
            "derives_from": "canonical.media_spend_yuan",
            "unit": "万元",
            "approved_formula": "spend / 10000",
            "required_filters": ["period", "platform"],
            "min_decimals": 1,
            "max_decimals": 2,
            "inputs": {
                "spend": {
                    "allowed_aggregations": ["sum"],
                    "required_filter_values": {"metric": "media_spend"},
                }
            },
        },
        {
            "id": "ads.gross_roi_d7_pct",
            "title": "D7 Gross Media ROI (%)",
            "derives_from": "canonical.media_spend_yuan",
            "unit": "%",
            "approved_formula": "(revenue / spend) * 100",
            "required_filters": ["period", "platform"],
            "align_filters": ["period", "platform"],
            "inputs": {
                "revenue": {
                    "allowed_aggregations": ["sum"],
                    "required_filter_values": {"metric": "d7_gross_revenue"},
                },
                "spend": {
                    "allowed_aggregations": ["sum"],
                    "required_filter_values": {"metric": "media_spend"},
                },
            },
        },
    ],
}


def _setup_media_buying_pilot(tmp_path):
    docx = pytest.importorskip("docx")
    workspace = tmp_path / "ws"
    init_workspace(workspace)

    # 1. Install pilot authoritative metrics
    metrics_dir = workspace / "metrics"
    metrics_dir.mkdir(parents=True, exist_ok=True)
    (metrics_dir / "media-buying.yaml").write_text(
        yaml.safe_dump(MEDIA_BUYING_METRICS, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )

    # 2. Ingest raw media-buying table into versioned source registry
    # iOS August: spend = 12,405,000 元 (1240.50 万元), D7 gross revenue = 2,282,520 元 -> ROI = 18.40%
    # Android August: spend = 8,000,000 元, D7 gross revenue = 2,000,000 元
    raw_csv = tmp_path / "ads_2026_08.csv"
    raw_csv.write_text(
        "period,platform,metric,amount\n"
        "2026-08,douyin_ios,media_spend,10000000\n"
        "2026-08,douyin_ios,media_spend,2405000\n"
        "2026-08,douyin_ios,d7_gross_revenue,2282520\n"
        "2026-08,douyin_android,media_spend,8000000\n"
        "2026-08,douyin_android,d7_gross_revenue,2000000\n",
        encoding="utf-8",
    )
    ingested = ingest_source(workspace, raw_csv)

    # 3. Create workflow with mandatory numeric delivery gate
    wf = workspace / "workflows" / "media-buying-report.yaml"
    wf.write_text(
        """id: media-buying-report
name: Media Buying Monthly Review
version: 1.0.0
description: Deliver verified media buying report
steps:
  - id: deliver_report
    type: output
    path: outputs/media-buying-2026-08.docx
    require_numeric_check: true
""",
        encoding="utf-8",
    )
    return workspace, ingested, docx


def _write_docx_report(docx_mod, path, *, spend_yuan="12,405,000", spend_wan="1,240.50", roi_pct="18.40"):
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = docx_mod.Document()
    doc.add_heading("2026年8月抖音 iOS 买量投放复盘报告", level=1)
    doc.add_paragraph(
        f"本期抖音 iOS 渠道精确账面消耗为：{spend_yuan} 元；"
        f"折合管理口径买量总投入：{spend_wan} 万元。"
    )
    table = doc.add_table(rows=2, cols=3)
    merged_summary = table.cell(0, 0).merge(table.cell(0, 2))
    merged_summary.text = f"核心回收指标（D7 毛回收率）：{roi_pct}%"
    table.cell(1, 0).text = "口径：抖音 iOS 2026-08"
    doc.save(path)


def _base_manifest(report_rel, ingested):
    return {
        "schema_version": 1,
        "require_metrics": True,
        "report": {"path": report_rel},
        "sources": {
            "ads_table": {
                "source_id": ingested["source_id"],
                "version": ingested["source_sha256"],
            }
        },
        "checks": [
            {
                "id": "ios_spend_yuan",
                "metric_id": "canonical.media_spend_yuan",
                "target": {"anchor": "精确账面消耗为：", "number_index": 0},
                "unit": "元",
                "decimals": 0,
                "inputs": {
                    "spend": {
                        "source": "ads_table",
                        "column": "amount",
                        "filters": {"period": "2026-08", "platform": "douyin_ios", "metric": "media_spend"},
                        "aggregation": "sum",
                        "expected_rows": 2,
                    }
                },
            },
            {
                "id": "ios_spend_wan",
                "metric_id": "ads.media_spend_wan",
                "target": {"anchor": "管理口径买量总投入："},
                "unit": "万元",
                "decimals": 2,
                "inputs": {
                    "spend": {
                        "source": "ads_table",
                        "column": "amount",
                        "filters": {"period": "2026-08", "platform": "douyin_ios", "metric": "media_spend"},
                        "aggregation": "sum",
                        "expected_rows": 2,
                    }
                },
                "formula": "spend / 10000",
            },
            {
                "id": "ios_d7_roi",
                "metric_id": "ads.gross_roi_d7_pct",
                "target": {"anchor": "核心回收指标（D7 毛回收率）："},
                "unit": "%",
                "decimals": 2,
                "inputs": {
                    "revenue": {
                        "source": "ads_table",
                        "column": "amount",
                        "filters": {"period": "2026-08", "platform": "douyin_ios", "metric": "d7_gross_revenue"},
                        "aggregation": "sum",
                        "expected_rows": 1,
                    },
                    "spend": {
                        "source": "ads_table",
                        "column": "amount",
                        "filters": {"period": "2026-08", "platform": "douyin_ios", "metric": "media_spend"},
                        "aggregation": "sum",
                        "expected_rows": 2,
                    },
                },
                "formula": "(revenue / spend) * 100",
            },
        ],
    }


def test_media_buying_pilot_blocks_roi_inversion_and_dimension_drift_then_delivers(tmp_path, capsys):
    workspace, ingested, docx_mod = _setup_media_buying_pilot(tmp_path)

    # Verify CLI metrics discovery works
    assert main(["metrics", "validate", "-w", str(workspace)]) == 0
    assert main(["metrics", "show", "ads.gross_roi_d7_pct", "-w", str(workspace)]) == 0
    capsys.readouterr()

    started = start_run(workspace, "media-buying-report.yaml")
    rid = started["run_id"]
    report_rel = started["resolved_outputs"]["deliver_report"]
    manifest_rel = started["resolved_numeric_manifests"]["deliver_report"]
    report_path = workspace / report_rel
    manifest_path = workspace / manifest_rel

    # Case 1: Self-consistent inverted ROI!
    # Suppose an author inverted ROI to (spend / revenue) * 100 = 543.48% in BOTH the DOCX and the manifest!
    _write_docx_report(docx_mod, report_path, roi_pct="543.48")
    record_step(workspace, rid, "deliver_report", "started")
    record_step(workspace, rid, "deliver_report", "completed")

    inverted_manifest = _base_manifest(report_rel, ingested)
    inverted_manifest["checks"][2]["formula"] = "(spend / revenue) * 100"
    manifest_path.write_text(yaml.safe_dump(inverted_manifest, allow_unicode=True, sort_keys=False), encoding="utf-8")
    with pytest.raises(ValueError, match="does not match metric 'ads.gross_roi_d7_pct' approved formula"):
        finish_run(workspace, rid, "completed")

    # Case 2: Formula string kept as (revenue / spend) * 100, but inputs swapped (feeding spend into 'revenue')!
    swapped_roles = _base_manifest(report_rel, ingested)
    swapped_roles["checks"][2]["inputs"]["revenue"]["filters"]["metric"] = "media_spend"
    swapped_roles["checks"][2]["inputs"]["spend"]["filters"]["metric"] = "d7_gross_revenue"
    manifest_path.write_text(yaml.safe_dump(swapped_roles, allow_unicode=True, sort_keys=False), encoding="utf-8")
    with pytest.raises(ValueError, match="violates metric 'ads.gross_roi_d7_pct' role constraint"):
        finish_run(workspace, rid, "completed")

    # Case 3: Platform dimension misalignment (numerator includes Android+iOS, denominator only iOS)!
    misaligned = _base_manifest(report_rel, ingested)
    misaligned["checks"][2]["inputs"]["revenue"]["filters"]["platform"] = ["douyin_ios", "douyin_android"]
    misaligned["checks"][2]["inputs"]["revenue"]["expected_rows"] = 2
    manifest_path.write_text(yaml.safe_dump(misaligned, allow_unicode=True, sort_keys=False), encoding="utf-8")
    with pytest.raises(ValueError, match="misaligned filter dimension 'platform'"):
        finish_run(workspace, rid, "completed")

    # Case 4: Unapproved check omitting metric_id when require_metrics is True
    missing_metric = copy.deepcopy(_base_manifest(report_rel, ingested))
    missing_metric["checks"][1].pop("metric_id")
    manifest_path.write_text(yaml.safe_dump(missing_metric, allow_unicode=True, sort_keys=False), encoding="utf-8")
    res_missing = validate_report_manifest(workspace, manifest_rel, require_pinned_sources=True)
    assert not res_missing["ok"]
    assert any("must bind an authoritative metric_id" in e for e in res_missing["errors"])

    # Case 5: Clean rerun with accurate DOCX report (12,405,000 元 | 1,240.50 万元 | 18.40%) passes gate!
    started_ok = start_run(workspace, "media-buying-report.yaml")
    rid_ok = started_ok["run_id"]
    rep_ok_rel = started_ok["resolved_outputs"]["deliver_report"]
    man_ok_rel = started_ok["resolved_numeric_manifests"]["deliver_report"]
    _write_docx_report(docx_mod, workspace / rep_ok_rel, spend_yuan="12,405,000", spend_wan="1,240.50", roi_pct="18.40")
    record_step(workspace, rid_ok, "deliver_report", "started")
    record_step(workspace, rid_ok, "deliver_report", "completed")

    valid_manifest = _base_manifest(rep_ok_rel, ingested)
    (workspace / man_ok_rel).write_text(
        yaml.safe_dump(valid_manifest, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    finished = finish_run(workspace, rid_ok, "completed", summary="Media buying pilot verified")
    assert finished["status"] == "completed"
    receipt = finished["numeric_verifications"]["deliver_report"]
    assert receipt["summary"] == {"total": 3, "passed": 3, "failed": 0, "errors": 0}
    assert receipt["sources"]["ads_table"]["registry_source_id"] == ingested["source_id"]
    assert receipt["sources"]["ads_table"]["registry_version"] == ingested["source_sha256"]


def _record_pilot_output(workspace, docx_mod):
    run = start_run(workspace, "media-buying-report.yaml")
    report_ref = run["resolved_outputs"]["deliver_report"]
    _write_docx_report(docx_mod, workspace / report_ref)
    record_step(workspace, run["run_id"], "deliver_report", "started")
    record_step(workspace, run["run_id"], "deliver_report", "completed")
    return run, report_ref, workspace / run["resolved_numeric_manifests"]["deliver_report"]


def test_workspace_authority_is_frozen_and_cannot_be_weakened_by_manifest(tmp_path):
    workspace, ingested, docx_mod = _setup_media_buying_pilot(tmp_path)
    policy = workspace / "manifests/workspace-policy.yaml"
    policy.write_text("schema_version: 1\nrequire_authoritative_metrics_for_outputs: true\n", encoding="utf-8")
    run, report_ref, manifest_file = _record_pilot_output(workspace, docx_mod)
    policy.write_text("schema_version: 1\nrequire_authoritative_metrics_for_outputs: false\n", encoding="utf-8")

    unbound = _base_manifest(report_ref, ingested)
    unbound["require_metrics"] = False
    unbound["checks"][2].pop("metric_id")
    manifest_file.write_text(yaml.safe_dump(unbound, allow_unicode=True), encoding="utf-8")
    with pytest.raises(ValueError, match="must bind an authoritative metric_id"):
        finish_run(workspace, run["run_id"], "completed")

    bound = _base_manifest(report_ref, ingested)
    bound["require_metrics"] = False
    manifest_file.write_text(yaml.safe_dump(bound, allow_unicode=True), encoding="utf-8")
    verdict = finish_run(workspace, run["run_id"], "completed")
    assert verdict["numeric_verifications"]["deliver_report"]["summary"]["passed"] == 3


def test_required_metric_ids_must_each_be_verified(tmp_path):
    workspace, ingested, docx_mod = _setup_media_buying_pilot(tmp_path)
    workflow_path = workspace / "workflows/media-buying-report.yaml"
    workflow = yaml.safe_load(workflow_path.read_text(encoding="utf-8"))
    required_id = "ads.gross_roi_d7_pct"
    workflow["steps"][0]["required_metric_ids"] = [required_id]
    workflow_path.write_text(yaml.safe_dump(workflow), encoding="utf-8")
    run, report_ref, manifest_file = _record_pilot_output(workspace, docx_mod)

    manifest = _base_manifest(report_ref, ingested)
    roi = manifest["checks"].pop()
    manifest_file.write_text(yaml.safe_dump(manifest, allow_unicode=True), encoding="utf-8")
    with pytest.raises(ValueError, match="Required metric IDs not verified: ads.gross_roi_d7_pct"):
        finish_run(workspace, run["run_id"], "completed")
    manifest["checks"].append(roi)
    manifest_file.write_text(yaml.safe_dump(manifest, allow_unicode=True), encoding="utf-8")
    verdict = finish_run(workspace, run["run_id"], "completed")
    assert verdict["numeric_verifications"]["deliver_report"]["required_metric_ids"] == [required_id]


def test_media_buying_joint_delivery_gates(tmp_path):
    """Synthetic end-to-end pilot; existing metric contracts remain authoritative."""
    import hashlib
    from wbo.data_quality import validate_data_quality
    from wbo.report_evidence import validate_report_evidence
    from wbo.runs import next_run_step, show_run

    workspace, ingested, docx_mod = _setup_media_buying_pilot(tmp_path)
    workflow_path = workspace / "workflows/media-buying-report.yaml"
    workflow = yaml.safe_load(workflow_path.read_text(encoding="utf-8"))
    workflow["steps"][0].update(
        require_data_quality_check=True,
        data_quality_manifest="outputs/media-buying-2026-08.quality.yaml",
        require_evidence_check=True,
        evidence_manifest="outputs/media-buying-2026-08.evidence.yaml",
        require_query_receipts=True,
    )
    workflow_path.write_text(yaml.safe_dump(workflow), encoding="utf-8")
    run = start_run(workspace, "media-buying-report.yaml")
    rid = run["run_id"]
    report_rel = run["resolved_outputs"]["deliver_report"]
    numeric_rel = run["resolved_numeric_manifests"]["deliver_report"]
    quality_rel = run["resolved_data_quality_manifests"]["deliver_report"]
    evidence_rel = run["resolved_evidence_manifests"]["deliver_report"]
    next_step = next_run_step(workspace, rid)
    assert next_step["data_quality_manifest"] == quality_rel
    assert next_step["evidence_manifest"] == evidence_rel
    _write_docx_report(docx_mod, workspace / report_rel)
    record_step(workspace, rid, "deliver_report", "started")
    record_step(workspace, rid, "deliver_report", "completed")

    def write(relative, data):
        path = workspace / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")

    src = {"source_id": ingested["source_id"], "version": ingested["source_sha256"]}
    sql = workspace / "materials/synthetic.sql"
    sql.write_text("SELECT period, platform, metric, amount FROM synthetic_fixture;", encoding="utf-8")
    receipt_rel = f"outputs/runs/{rid}/query.receipt.yaml"
    receipt = {"schema_version": 1, "query": {
        "sql_path": "materials/synthetic.sql", "sql_sha256": hashlib.sha256(sql.read_bytes()).hexdigest(),
        "job_id": "self-reported-synthetic-job"}, "result": src}
    quality = {"schema_version": 1, "sources": {"ads": {**src, "query_receipt": receipt_rel}},
        "checks": [
            {"id": "columns", "type": "required_columns", "source": "ads",
             "columns": ["period", "platform", "metric", "amount"]},
            {"id": "decimal", "type": "column_type", "source": "ads", "column": "amount", "expected_type": "decimal"},
            {"id": "dimensions", "type": "required_partitions", "source": "ads",
             "columns": ["period", "platform", "metric"],
             "values": [["2026-08", "douyin_ios", "media_spend"], ["2026-08", "douyin_ios", "d7_gross_revenue"],
                        ["2026-08", "douyin_android", "media_spend"], ["2026-08", "douyin_android", "d7_gross_revenue"]]},
        ]}
    statement = "本期抖音 iOS 渠道精确账面消耗为：12,405,000 元"
    evidence = {"schema_version": 1, "report": {"path": report_rel}, "numeric_manifest": numeric_rel,
        "claims": [{"id": "spend", "statement": statement,
                    "target": {"block_text": statement + "；折合管理口径买量总投入：1,240.50 万元。"},
                    "evidence": [{"type": "numeric_check", "check_id": "ios_spend_yuan"}]}]}
    numeric = _base_manifest(report_rel, ingested)
    write(numeric_rel, numeric)
    write(receipt_rel, receipt)
    write(quality_rel, quality)
    write(evidence_rel, evidence)
    assert validate_data_quality(workspace, quality_rel, require_query_receipts=True)["ok"]
    assert validate_report_evidence(workspace, evidence_rel)["ok"]

    # A valid numeric report cannot substitute for a failed quality check.
    quality["checks"][-1]["values"].append(["2026-09", "douyin_ios", "media_spend"])
    write(quality_rel, quality)
    with pytest.raises(ValueError, match="Data quality verification failed"):
        finish_run(workspace, rid, "completed")
    quality["checks"][-1]["values"].pop()
    write(quality_rel, quality)

    # Two separately passing manifests using different valid source versions must fail jointly.
    original = tmp_path / "ads_2026_08.csv"
    original.write_text(original.read_text(encoding="utf-8").replace("10000000", "10000001"), encoding="utf-8")
    newer = ingest_source(workspace, original)
    assert newer["source_id"] == src["source_id"]
    assert newer["source_sha256"] != src["version"]
    quality["sources"]["ads"]["version"] = newer["source_sha256"]
    receipt["result"] = {"source_id": newer["source_id"], "version": newer["source_sha256"]}
    write(quality_rel, quality)
    write(receipt_rel, receipt)
    assert validate_data_quality(workspace, quality_rel, require_query_receipts=True)["ok"]
    assert validate_report_manifest(workspace, numeric_rel, require_pinned_sources=True)["ok"]
    with pytest.raises(ValueError, match="identical registered source versions"):
        finish_run(workspace, rid, "completed")
    quality["sources"]["ads"]["version"] = src["version"]
    receipt["result"] = src
    write(quality_rel, quality)
    write(receipt_rel, receipt)

    # An independently passing copied numeric manifest is not the run's frozen manifest.
    copied = f"outputs/runs/{rid}/copied.numeric.yaml"
    write(copied, numeric)
    evidence["numeric_manifest"] = copied
    write(evidence_rel, evidence)
    assert validate_report_evidence(workspace, evidence_rel)["ok"]
    with pytest.raises(ValueError, match="this run's numeric manifest"):
        finish_run(workspace, rid, "completed")
    evidence["numeric_manifest"] = numeric_rel
    write(evidence_rel, evidence)

    sql.write_text("SELECT 0 AS amount;", encoding="utf-8")
    with pytest.raises(ValueError, match="SQL_HASH_MISMATCH"):
        finish_run(workspace, rid, "completed")
    sql.write_text("SELECT period, platform, metric, amount FROM synthetic_fixture;", encoding="utf-8")
    assert show_run(workspace, rid)["status"] == "running"
    finished = finish_run(workspace, rid, "completed")
    delivery = finished["delivery_verifications"]["deliver_report"]
    assert finished["numeric_verifications"]["deliver_report"]["summary"]["passed"] == 3
    assert delivery["data_quality"]["ok"]
    assert delivery["evidence"]["claims"][0]["semantic_correctness"] == "not_assessed"
    assert delivery["data_quality"]["query_receipts"]["ads"]["execution_metadata"]["evidence_level"] == "agent_reported"
    for verdict in (delivery["data_quality"], delivery["evidence"], delivery["data_quality"]["query_receipts"]["ads"]):
        snapshot = workspace / verdict["manifest_snapshot_path"]
        assert hashlib.sha256(snapshot.read_bytes()).hexdigest() == verdict["manifest_sha256"]
