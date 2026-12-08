from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
import re
from pathlib import Path
import subprocess
import sys

import pytest
import yaml

from wbo import runs, step_artifacts
from wbo.ingest import ingest_source
from wbo.source_registry import load_registry, reference
from wbo.workflow import validate_workflow
from wbo.workspace import init_workspace


CORRECT_CSV = b"\xef\xbb\xbfperiod,item_id,amount\r\n2026-11,A,10\r\n2026-11,B,15\r\n"


def _definition():
    return {
        "id": "verified-table-handoff",
        "name": "Verified table handoff",
        "version": "1",
        "description": "Check a CSV before the summary step consumes it.",
        "inputs": [{"id": "period", "type": "text", "required": True}],
        "steps": [
            {
                "id": "extract",
                "type": "action",
                "executor": {"kind": "tool", "name": "fixture.read_table"},
                "args": {"period": {"input": "period"}},
                "artifacts": {
                    "rows": {
                        "format": "csv",
                        "checks": {
                            "required_columns": ["period", "item_id", "amount"],
                            "min_rows": 1,
                            "unique_by": ["period", "item_id"],
                            "column_equals": {"period": {"input": "period"}},
                        },
                    },
                },
            },
            {
                "id": "summarize",
                "type": "action",
                "executor": {"kind": "agent", "instruction": "Summarize the accepted rows."},
                "args": {"table": {"artifact": "extract.rows"}, "period": {"input": "period"}},
                "artifacts": {
                    "summary": {
                        "format": "json",
                        "checks": {
                            "required_fields": {"period": "string", "row_count": "integer", "total": "number"},
                            "field_equals": {"period": {"input": "period"}},
                            "artifact_refs": "evidence",
                        },
                    },
                },
            },
        ],
    }


def _workspace(tmp_path, definition=None):
    workspace = tmp_path / "workspace"
    init_workspace(workspace)
    (workspace / "workflows" / "verified-table-handoff.yaml").write_text(
        yaml.safe_dump(definition or _definition(), allow_unicode=True), encoding="utf-8"
    )
    return workspace


def _start(workspace, period="2026-11"):
    return runs.start_run(workspace, "verified-table-handoff.yaml", {"period": period})["run_id"]


def _stage(workspace, started, artifact, content):
    path = workspace / started["artifacts"][artifact]["stage_path"]
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")
    return path


def _result(workspace, run_id, started, status="succeeded", **kwargs):
    return runs.record_action_result(workspace, run_id, started["step_id"], started["attempt"], status, **kwargs)


def _accepted_rows(workspace, run_id):
    started = runs.record_step(workspace, run_id, "extract", "started")
    staged = _stage(workspace, started, "rows", CORRECT_CSV)
    result = _result(workspace, run_id, started)
    assert result["outcome"] == "accepted", result
    return started, staged, result["artifacts"]["rows"]


def _summary(artifact):
    return {
        "period": "2026-11",
        "row_count": 2,
        "total": 25,
        "evidence": [{"artifact_id": artifact["artifact_id"], "sha256": artifact["sha256"]}],
    }


def _cli(workspace, *args, code=0, local_codepage=False):
    env = os.environ.copy()
    if local_codepage:
        env.update(PYTHONIOENCODING="cp1252", PYTHONUTF8="0")
    process = subprocess.run(
        [sys.executable, "-B", "-m", "wbo", "run", *args, "-w", str(workspace)],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        env=env,
        timeout=25,
    )
    assert process.returncode == code, process.stderr.decode("utf-8", errors="replace")
    return json.loads(process.stdout.decode("utf-8")), process.stdout


def test_cli_automatically_passes_the_frozen_result(tmp_path):
    import csv

    workspace = _workspace(tmp_path)
    run, _ = _cli(workspace, "start", "verified-table-handoff.yaml", "-i", "period=2026-11")
    run_id = run["run_id"]

    ready, _ = _cli(workspace, "next", run_id)
    assert ready["step_id"] == "extract" and ready["state"] == "ready"
    assert ready["args"] == {"period": "2026-11"}
    started, _ = _cli(workspace, "step", run_id, "extract", "--status", "started")
    reopened, _ = _cli(workspace, "next", run_id)
    assert reopened["attempt"] == started["attempt"]
    assert reopened["artifacts"] == started["artifacts"]

    stage = _stage(workspace, started, "rows", CORRECT_CSV)
    accepted, _ = _cli(workspace, "result", run_id, "extract", "--attempt", started["attempt"], "--status", "succeeded")
    assert accepted["outcome"] == "accepted"
    downstream, _ = _cli(workspace, "next", run_id)
    table = downstream["args"]["table"]
    assert table == accepted["artifacts"]["rows"]
    assert table["sha256"] == sha256(CORRECT_CSV).hexdigest()
    assert workspace / table["path"] != stage
    stage.write_bytes(b"changed after acceptance")

    started, _ = _cli(workspace, "step", run_id, "summarize", "--status", "started")
    assert started["args"]["table"] == table
    with (workspace / started["args"]["table"]["path"]).open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    summary = {
        "period": started["args"]["period"],
        "row_count": len(rows),
        "total": sum(int(row["amount"]) for row in rows),
        "evidence": [{"artifact_id": table["artifact_id"], "sha256": table["sha256"]}],
    }
    assert (summary["row_count"], summary["total"]) == (2, 25)
    _stage(workspace, started, "summary", summary)
    result, _ = _cli(workspace, "result", run_id, "summarize", "--attempt", started["attempt"], "--status", "succeeded")
    assert result["input_artifacts"]["table"] == summary["evidence"][0]
    assert json.loads((workspace / result["artifacts"]["summary"]["path"]).read_text(encoding="utf-8")) == summary
    final_check, _ = _cli(workspace, "next", run_id)
    assert final_check["state"] == "ready_to_finish"
    finished, _ = _cli(workspace, "finish", run_id, "--status", "completed")
    assert finished["status"] == "completed"
    final, _ = _cli(workspace, "next", run_id)
    assert final["state"] == "finished"


@pytest.mark.parametrize(
    ("data", "error"),
    [
        (b"period,item_id\n2026-11,A\n", "MISSING_COLUMN"),
        (b"period,item_id,amount\n2026-10,A,10\n", "VALUE_MISMATCH"),
        (b"period,item_id,amount\n2026-11 ,A,10\n", "VALUE_MISMATCH"),
        (b"period,item_id,amount\n2026-11,A,10\n2026-11,A,15\n", "DUPLICATE_KEY"),
        (b"period,item_id,amount\n2026-11, ,10\n", "EMPTY_KEY"),
        (b"period,item_id,amount\n2026-11,A,10\n,,\n", "EMPTY_KEY"),
        (b"period,item_id,amount\n2026-11,A,10\n,\n", "INVALID_FORMAT"),
        (b"period,item_id,amount\n", "MIN_ROWS"),
        (b'period,item_id,amount\n2026-11,"A,10\n', "INVALID_FORMAT"),
    ],
)
def test_csv_errors_keep_the_downstream_step_blocked(tmp_path, data, error):
    workspace = _workspace(tmp_path)
    run_id = _start(workspace)
    started = runs.record_step(workspace, run_id, "extract", "started")
    _stage(workspace, started, "rows", data)
    result = _result(workspace, run_id, started)
    assert result["outcome"] == "rejected"
    assert result["artifacts"] == {}
    assert error in {item["code"] for item in result["issues"]}
    pending = runs.next_run_step(workspace, run_id)
    assert (pending["state"], pending["step_id"]) == ("failed", "extract")
    with pytest.raises(ValueError, match="Earlier workflow steps"):
        runs.record_step(workspace, run_id, "summarize", "started")


def test_multi_artifact_step_publishes_nothing_if_one_file_fails_checks(tmp_path):
    definition = _definition()
    definition["steps"][0]["artifacts"]["z-control"] = {
        "format": "json", "checks": {"required_fields": {"period": "string"}},
    }
    workspace = _workspace(tmp_path, definition)
    run_id = _start(workspace)
    started = runs.record_step(workspace, run_id, "extract", "started")
    _stage(workspace, started, "rows", CORRECT_CSV)
    _stage(workspace, started, "z-control", {})
    result = _result(workspace, run_id, started)
    assert result["outcome"] == "rejected"
    assert result["artifacts"] == {}
    assert [(entry["code"], entry["artifact"], entry["field"]) for entry in result["issues"]] == [
        ("INVALID_FIELD", "z-control", "period"),
    ]
    assert not (workspace / ".wbo/runs" / run_id / "artifacts").exists()


def test_failed_attempt_is_consumed_and_tool_failure_closes_attempt(tmp_path):
    workspace = _workspace(tmp_path)
    run_id = _start(workspace)
    first = runs.record_step(workspace, run_id, "extract", "started")
    with pytest.raises(ValueError, match="Use wbo run result"):
        runs.record_step(workspace, run_id, "extract", "completed")
    failed = _result(workspace, run_id, first)
    assert failed["issues"][0]["code"] == "MISSING_ARTIFACT"
    _stage(workspace, first, "rows", CORRECT_CSV)
    assert _result(workspace, run_id, first) == failed

    second = runs.record_step(workspace, run_id, "extract", "started")
    assert second["attempt"] != first["attempt"]
    assert second["artifacts"]["rows"]["stage_path"] != first["artifacts"]["rows"]["stage_path"]
    assert _result(workspace, run_id, first)["issues"][0]["code"] == "STALE_ATTEMPT"
    failed = _result(workspace, run_id, second, "failed", summary="Tool unavailable", tool_receipt="read-17")
    assert failed["issues"][0]["code"] == "EXECUTION_FAILED"
    assert failed["issues"][0]["message"] == "Tool unavailable"
    assert failed["tool_receipt"] == "read-17"
    assert runs.next_run_step(workspace, run_id)["state"] == "failed"

    third = runs.record_step(workspace, run_id, "extract", "started")
    _stage(workspace, third, "rows", CORRECT_CSV)
    accepted = _result(workspace, run_id, third)
    assert accepted["outcome"] == "accepted"
    assert _result(workspace, run_id, third) == accepted
    assert runs.next_run_step(workspace, run_id)["step_id"] == "summarize"


def test_native_cli_error_is_utf8_and_nonzero_with_local_codepage(tmp_path):
    definition = _definition()
    definition["steps"][0]["artifacts"]["rows"]["checks"]["required_columns"].append("金额")
    workspace = _workspace(tmp_path, definition)
    run_id = _start(workspace)
    started, raw = _cli(workspace, "step", run_id, "extract", "--status", "started", local_codepage=True)
    assert "金额".encode("utf-8") in raw
    _stage(workspace, started, "rows", CORRECT_CSV)
    result, raw = _cli(
        workspace, "result", run_id, "extract", "--attempt", started["attempt"], "--status", "succeeded",
        code=1,
        local_codepage=True,
    )
    assert "金额".encode("utf-8") in raw
    assert result["issues"][0]["code"] == "MISSING_COLUMN"
    assert result["issues"][0]["field"] == "金额"
    for call in (("next", run_id), ("resume", run_id), ("show", run_id), ("list",)):
        _, output = _cli(workspace, *call, local_codepage=True)
        assert "金额".encode("utf-8") in output


@pytest.mark.parametrize(("total", "error"), [(None, "INVALID_FIELD"), ("25", "INVALID_FIELD")])
def test_invalid_json_cannot_finish_a_run(tmp_path, total, error):
    workspace = _workspace(tmp_path)
    run_id = _start(workspace)
    _, _, rows = _accepted_rows(workspace, run_id)
    started = runs.record_step(workspace, run_id, "summarize", "started")
    summary = _summary(rows)
    if total is None:
        del summary["total"]
    else:
        summary["total"] = total
    _stage(workspace, started, "summary", summary)
    result = _result(workspace, run_id, started)
    assert result["issues"][0]["code"] == error
    with pytest.raises(ValueError, match="unfinished steps"):
        runs.finish_run(workspace, run_id, "completed")


def test_json_artifact_references_require_explicit_args_and_matching_hashes(tmp_path):
    definition = _definition()
    definition["steps"][0]["artifacts"]["control"] = {"format": "json"}
    workspace = _workspace(tmp_path, definition)
    run_id = _start(workspace)
    started = runs.record_step(workspace, run_id, "extract", "started")
    _stage(workspace, started, "rows", CORRECT_CSV)
    _stage(workspace, started, "control", {"status": "ok"})
    outputs = _result(workspace, run_id, started)["artifacts"]

    for wrong in (
        {name: outputs["control"][name] for name in ("artifact_id", "sha256")},
        {"artifact_id": "extract.rows", "sha256": "0" * 64},
    ):
        started = runs.record_step(workspace, run_id, "summarize", "started")
        summary = {**_summary(outputs["rows"]), "evidence": [wrong]}
        _stage(workspace, started, "summary", summary)
        assert _result(workspace, run_id, started)["issues"][0]["code"] == "INVALID_ARTIFACT_REF"

    started = runs.record_step(workspace, run_id, "summarize", "started")
    _stage(workspace, started, "summary", _summary(outputs["rows"]))
    assert _result(workspace, run_id, started)["outcome"] == "accepted"


def test_json_source_reference_uses_the_workspace_registry(tmp_path):
    definition = _definition()
    definition["steps"][1]["artifacts"]["summary"]["checks"]["source_refs"] = "sources"
    workspace = _workspace(tmp_path, definition)
    (workspace / "inbox" / "source.txt").write_text("Fixture", encoding="utf-8")
    ingest_source(workspace, "inbox/source.txt")
    source = load_registry(workspace)["sources"][0]
    ref = reference(source, source["versions"][0])

    run_id = _start(workspace)
    _, _, rows = _accepted_rows(workspace, run_id)
    started = runs.record_step(workspace, run_id, "summarize", "started")
    _stage(workspace, started, "summary", {**_summary(rows), "sources": [{**ref, "version": "0" * 64}]})
    assert _result(workspace, run_id, started)["issues"][0]["code"] == "INVALID_SOURCE_REF"

    started = runs.record_step(workspace, run_id, "summarize", "started")
    _stage(workspace, started, "summary", {**_summary(rows), "sources": [ref]})
    assert _result(workspace, run_id, started)["outcome"] == "accepted"


def test_verified_artifact_is_checked_before_use_and_finish(tmp_path):
    workspace = _workspace(tmp_path)
    run_id = _start(workspace)
    _, _, rows = _accepted_rows(workspace, run_id)
    frozen = workspace / rows["path"]
    frozen.write_bytes(b"changed")
    assert runs.next_run_step(workspace, run_id)["issues"][0]["code"] == "ARTIFACT_CHANGED"
    with pytest.raises(ValueError, match="missing or changed"):
        runs.record_step(workspace, run_id, "summarize", "started")

    frozen.write_bytes(CORRECT_CSV)
    started = runs.record_step(workspace, run_id, "summarize", "started")
    _stage(workspace, started, "summary", _summary(rows))
    frozen.write_bytes(b"changed again")
    assert _result(workspace, run_id, started)["issues"][0]["code"] == "ARTIFACT_CHANGED"

    frozen.write_bytes(CORRECT_CSV)
    started = runs.record_step(workspace, run_id, "summarize", "started")
    _stage(workspace, started, "summary", _summary(rows))
    assert _result(workspace, run_id, started)["outcome"] == "accepted"
    frozen.write_bytes(b"changed before finish")
    with pytest.raises(ValueError, match="missing or changed"):
        runs.finish_run(workspace, run_id, "completed")


def test_unrecorded_candidate_is_not_visible_and_retry_only_records_once(tmp_path, monkeypatch):
    workspace = _workspace(tmp_path)
    run_id = _start(workspace)
    started = runs.record_step(workspace, run_id, "extract", "started")
    _stage(workspace, started, "rows", CORRECT_CSV)
    with monkeypatch.context() as scoped:
        def interrupted(*_):
            raise OSError("simulated failure before recording completion")

        scoped.setattr(runs, "_append", interrupted)
        with pytest.raises(OSError, match="before recording"):
            _result(workspace, run_id, started)
        assert runs.next_run_step(workspace, run_id)["step_id"] == "extract"

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(_result, workspace, run_id, started)
        second = executor.submit(_result, workspace, run_id, started)
        assert first.result() == second.result()
        assert first.result()["outcome"] == "accepted"
    events = runs.show_run(workspace, run_id)["events"]
    assert sum(e.get("step_id") == "extract" and e.get("status") == "completed" for e in events) == 1


def test_workflow_checks_refs_and_rules(tmp_path):
    definition = _definition()
    artifacts = definition["steps"][0]["artifacts"]
    artifacts["rows"]["checks"]["unknown_rule"] = True
    definition["steps"][0]["args"]["table"] = {"artifact": "summarize.summary"}
    definition["steps"][1]["args"]["table"] = {"artifact": "extract.undeclared"}
    errors = validate_workflow(definition)
    assert sum("earlier action" in error for error in errors) == 2
    assert any("unknown csv check" in error for error in errors)
    workspace = _workspace(tmp_path, definition)
    with pytest.raises(ValueError, match="Invalid workflow"):
        _start(workspace)


def test_logical_artifact_names_use_short_portable_files(tmp_path):
    definition = _definition()
    logical_names = ("NUL", "nul", "result" + "x" * 90)
    for name in logical_names:
        definition["steps"][0]["artifacts"][name] = {"format": "json"}
    workspace = _workspace(tmp_path, definition)
    run_id = _start(workspace)
    started = runs.record_step(workspace, run_id, "extract", "started")
    _stage(workspace, started, "rows", CORRECT_CSV)
    staged_names = set()
    for index, name in enumerate(logical_names, start=2):
        path = _stage(workspace, started, name, {"value": index})
        assert re.fullmatch(r"artifact-[0-9]+\.json", path.name)
        assert path.name not in staged_names
        staged_names.add(path.name)
    result = _result(workspace, run_id, started)
    assert result["outcome"] == "accepted"
    for index, name in enumerate(logical_names, start=2):
        formal = workspace / result["artifacts"][name]["path"]
        assert json.loads(formal.read_text(encoding="utf-8"))["value"] == index


def test_json_parser_recursion_error_is_a_structured_single_attempt_failure(tmp_path, monkeypatch):
    workspace = _workspace(tmp_path)
    run_id = _start(workspace)
    _, _, rows = _accepted_rows(workspace, run_id)
    started = runs.record_step(workspace, run_id, "summarize", "started")
    _stage(workspace, started, "summary", _summary(rows))

    def parser_depth_exceeded(*args, **kwargs):
        raise RecursionError("JSON nesting exceeds parser limit")

    with monkeypatch.context() as scoped:
        scoped.setattr(step_artifacts, "_json_issues", parser_depth_exceeded)
        result = _result(workspace, run_id, started)
    assert result["issues"][0]["code"] == "INVALID_FORMAT"
    assert runs.next_run_step(workspace, run_id)["state"] == "failed"
    assert _result(workspace, run_id, started) == result



def test_jsonl_keeps_unicode_tool_receipts_readable(tmp_path):
    workspace = _workspace(tmp_path)
    run_id = _start(workspace)
    started = runs.record_step(workspace, run_id, "extract", "started")
    _stage(workspace, started, "rows", CORRECT_CSV)
    receipt_id = "原工具\u2028回执"
    result = _result(workspace, run_id, started, tool_receipt=receipt_id)
    assert result["tool_receipt"] == receipt_id
    assert runs.next_run_step(workspace, run_id)["step_id"] == "summarize"
    assert _result(workspace, run_id, started) == result


def test_literal_requires_string_json_object_keys():
    definition = _definition()
    definition["steps"][0]["args"]["extra"] = {"literal": [{"outer": {1: "first", "1": "second"}}]}
    assert any("JSON with string object keys" in error for error in validate_workflow(definition))



def test_period_rule_uses_the_same_workflow_with_another_input(tmp_path):
    workspace = _workspace(tmp_path)
    run_id = _start(workspace, period="2027-01")
    started = runs.record_step(workspace, run_id, "extract", "started")
    assert started["args"]["period"] == "2027-01"
    _stage(workspace, started, "rows", CORRECT_CSV.replace(b"2026-11", b"2027-01"))
    assert _result(workspace, run_id, started)["outcome"] == "accepted"
    assert runs.next_run_step(workspace, run_id)["args"]["period"] == "2027-01"


def test_next_preserves_human_approval_between_actions(tmp_path):
    definition = _definition()
    definition["steps"].insert(1, {"id": "review", "type": "user_approval", "prompt": "Review rows."})
    workspace = _workspace(tmp_path, definition)
    run_id = _start(workspace)
    _accepted_rows(workspace, run_id)
    assert runs.next_run_step(workspace, run_id)["step_id"] == "review"
    runs.record_step(workspace, run_id, "review", "started")
    pending = runs.next_run_step(workspace, run_id)
    assert (pending["step_id"], pending["state"]) == ("review", "waiting_approval")
    with pytest.raises(ValueError, match="Earlier workflow steps"):
        runs.record_step(workspace, run_id, "summarize", "started")
