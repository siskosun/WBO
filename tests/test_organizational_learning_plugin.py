from pathlib import Path
import builtins
import hashlib
import json
import sys

import pytest
import yaml

from wbo import runs
from wbo.assets import export_skills
from wbo.cli import main
from wbo.ingest import ingest_pending, ingest_source
from wbo.plugins import install_plugin, set_plugin_enabled, validate_active_plugin_set
from wbo.review import list_reviews, read_note
from wbo.search import search_workspace
from wbo.source_registry import find_source, find_version, load_registry, reference
from wbo.validate import validate_workspace
from wbo.workflow import load_workflow, validate_workflow
from wbo.workspace import init_workspace

PACKAGE = Path(__file__).resolve().parents[1] / "examples" / "plugins" / "organizational-learning"
PID = "organizational-learning"
REFS = {
    "context-prepare": ("context-brief.md",),
    "decision-challenge": ("decision-review.md",),
    "learning-distill": ("candidate-record.md", "rule-promotion.md", "replay-case.md", "replay-examples.md"),
}
BRIEF = "Review the decision using the available evidence."
DECISION = {
    "scope": "Qualitative synthetic decision",
    "conclusion": "Keep the decision narrow",
    "evidence": [],
    "alternatives": [],
    "limitations": ["No causal claim"],
    "invalidation": [],
}


@pytest.fixture
def ws(tmp_path):
    workspace = tmp_path / "ws"
    init_workspace(workspace)
    installed = install_plugin(workspace, PACKAGE)
    assert installed["id"] == PID
    assert installed["active_version"] == "0.2.2"
    return workspace


def test_install_validation_export_and_prune(ws, tmp_path):
    assert validate_active_plugin_set(ws)["ok"]
    assert validate_workspace(ws)["ok"]
    for command in (("plugin", "check"), ("metrics", "validate"), ("workflows", "validate"), ("validate",)):
        assert main([*command, "-w", str(ws)]) == 0
    for path in PACKAGE.rglob("*"):
        if path.is_file():
            assert b"\r\n" not in path.read_bytes(), path
    dest = tmp_path / "client"
    export_skills(ws, dest, sync=True, apply=True, include_plugins=True)
    for slug, names in REFS.items():
        exported = dest / f"wbo-{PID}-{slug}"
        assert f"name: wbo-{PID}-{slug}" in (exported / "SKILL.md").read_text(encoding="utf-8")
        for name in names:
            assert (exported / "references" / name).read_bytes() == (PACKAGE / "skills" / slug / "references" / name).read_bytes()
    hits = search_workspace(ws, "上下文准备 context prepare", top_k=30)
    assert any(hit["path"].startswith(f"plugin:{PID}/") and "context-prepare" in hit["path"] for hit in hits)
    set_plugin_enabled(ws, PID, False)
    export_skills(ws, dest, sync=True, include_plugins=True, prune_plugins=True, apply=False)
    assert (dest / f"wbo-{PID}-context-prepare").is_dir()
    dirty = dest / f"wbo-{PID}-decision-challenge" / "SKILL.md"
    dirty.write_text(dirty.read_text(encoding="utf-8") + "\nlocal edit\n", encoding="utf-8")
    export_skills(ws, dest, sync=True, include_plugins=True, prune_plugins=True, apply=True)
    assert dirty.is_file()
    assert not (dest / f"wbo-{PID}-context-prepare").exists()
    assert not (dest / f"wbo-{PID}-learning-distill").exists()


def test_distill_pins_only_required_originals_and_preserves_history(ws, capsys):
    def ingest(name, text):
        path = ws / "inbox" / f"{name}.md"
        path.write_text(text, encoding="utf-8")
        return ingest_source(ws, path)

    def synthesize(title, *receipts):
        args = ["note", "new", title, "--type", "synthesis", "-w", str(ws)]
        for receipt in receipts:
            args.extend(["--source", receipt["material_path"]])
        capsys.readouterr()
        assert main(args) == 0
        return json.loads(capsys.readouterr().out)["path"]

    cohort = ingest("cohort", "October registrations")
    metric = ingest("metric", "Seven days per account")
    ingest("background", "Marketing calendar")
    path = synthesize("RetentionAudit initial", cohort, metric, cohort)
    with (ws / path).open("a", encoding="utf-8") as f:
        f.write("\nBackground only: Marketing calendar.\n")
    snapshot = (ws / path).read_bytes()
    ingest("background", "Corrected calendar")
    assert not list_reviews(ws)["pending_review"]

    revised = ingest("metric", "Seven days per person")
    current = synthesize("RetentionAudit recalculation", cohort, revised)
    pending = list_reviews(ws)["pending_review"]
    assert [(item["note"], item["referenced_version"], item["latest_version"])
            for item in pending] == [(path, metric["source_sha256"], revised["source_sha256"])]
    hits = search_workspace(ws, "RetentionAudit", scope="wiki", view="all")
    states = {item["path"]: item["source_review_status"] for item in hits}
    assert states[path] == "pending" and states[current] == "current"
    assert (ws / path).read_bytes() == snapshot
    refs = read_note(ws / path)[0]["sources"]
    assert len(refs) == 2
    assert {(r["id"], r["version"]) for r in refs} == {
        (r["source_id"], r["source_sha256"]) for r in (cohort, metric)
    }
    assert (ws / metric["material_path"]).read_text(encoding="utf-8") == "Seven days per account"


def test_candidate_isolation(ws):
    token = "quarantinedlearningfixturezz"
    candidate = ws / ".wbo" / "learning-candidates" / "test"
    candidate.mkdir(parents=True)
    (candidate / "candidate.json").write_text(json.dumps({"status": "candidate", "statement": token}), encoding="utf-8")
    (candidate / "proposal.md").write_text(f"# {token}\n{token}\n", encoding="utf-8")
    assert not search_workspace(ws, token)
    assert not list((ws / "wiki").rglob(f"*{token}*"))
    ingest_pending(ws)
    assert (candidate / "proposal.md").is_file()
    assert not any(token in json.dumps(item) for item in load_registry(ws)["sources"])


def _start(ws, numeric=False):
    file = "learning-cycle-report.yaml" if numeric else "learning-cycle.yaml"
    run = runs.start_run(ws, f"{PID}:{file}", {"task_brief": BRIEF})
    assert run["inputs"]["task_brief"] == BRIEF
    assert not run["input_snapshots"]
    snapshot = yaml.safe_load((ws / run["snapshot_path"]).read_text(encoding="utf-8"))
    assert [s["id"] for s in snapshot["steps"]] == [
        "prepare_context", "record_context", "execute_task", "challenge_decision",
        "deliver_output", "review_gate", "human_review",
    ]
    for slug in ("context-prepare", "decision-challenge"):
        for name in REFS[slug]:
            archive = ws / ".wbo" / "runs" / run["run_id"] / "plugin-assets" / PID / "skills" / slug / "references" / name
            assert archive.read_bytes() == (PACKAGE / "skills" / slug / "references" / name).read_bytes()
            assert archive.relative_to(ws).as_posix() in run["plugin_asset_sha256"]
    return run


def _step(ws, rid, sid):
    runs.record_step(ws, rid, sid, "started")
    return runs.record_step(ws, rid, sid, "completed")


def _submit(ws, rid, step, artifact, payload):
    started = runs.record_step(ws, rid, step, "started")
    stage = ws / started["artifacts"][artifact]["stage_path"]
    stage.parent.mkdir(parents=True, exist_ok=True)
    stage.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return runs.record_action_result(ws, rid, step, started["attempt"], "succeeded")


def _context(ws, run):
    rid = run["run_id"]
    _step(ws, rid, "prepare_context")
    bad = _submit(ws, rid, "record_context", "context", {"task_brief": BRIEF})
    assert bad["outcome"] == "rejected"
    with pytest.raises(ValueError, match="Earlier workflow steps"):
        runs.record_step(ws, rid, "execute_task", "started")
    good = _submit(ws, rid, "record_context", "context", {
        "task_brief": BRIEF, "selected": [], "constraints": [], "conflicts": [],
        "limitations": ["Synthetic mechanism test"], "source_refs": [],
    })
    assert good["outcome"] == "accepted"
    _step(ws, rid, "execute_task")
    runs.record_step(ws, rid, "challenge_decision", "started")
    runs.record_step(ws, rid, "challenge_decision", "failed", "Synthetic unresolved blocker")
    with pytest.raises(ValueError, match="Earlier workflow steps"):
        runs.record_step(ws, rid, "deliver_output", "started")
    _step(ws, rid, "challenge_decision")
    return good["artifacts"]["context"]


def _output(ws, run, payload):
    rid = run["run_id"]
    output = ws / run["resolved_outputs"]["deliver_output"]
    output.parent.mkdir(parents=True, exist_ok=True)
    runs.record_step(ws, rid, "deliver_output", "started")
    with pytest.raises(ValueError, match="existing file"):
        runs.record_step(ws, rid, "deliver_output", "completed")
    output.write_text(payload, encoding="utf-8")
    completion = runs.record_step(ws, rid, "deliver_output", "completed")
    assert completion["output_sha256"] == hashlib.sha256(output.read_bytes()).hexdigest()
    return completion


def _review(context, output, numeric=False, refs=None, blockers=0):
    return {
        "task_brief": BRIEF, "delivery_kind": "numeric_report" if numeric else "qualitative_decision",
        "review_status": "blocked" if blockers else "ready", "unresolved_blockers": blockers,
        "deliverable_path": output["output_ref"], "deliverable_sha256": output["output_sha256"],
        "numeric_preflight": "passed" if numeric else "not_applicable",
        "findings": [{"severity": "blocker", "status": "unresolved"}] if blockers else [],
        "limitations": ["Synthetic test; no semantic validation claim"],
        "context_refs": [{"artifact_id": context["artifact_id"], "sha256": context["sha256"]}],
        "source_refs": refs or [],
    }


def _approve(ws, rid, monkeypatch):
    runs.record_step(ws, rid, "human_review", "started")
    with pytest.raises(ValueError, match="No recorded interactive human approval"):
        runs.record_step(ws, rid, "human_review", "completed")
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    with pytest.raises(ValueError, match="interactive terminal"):
        runs.approve_step(ws, rid, "human_review", "test-fixture")
    # Simulated trusted-terminal interaction in unit tests only.
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(builtins, "input", lambda: f"APPROVE {rid[:8]} human_review")
    runs.approve_step(ws, rid, "human_review", "test-fixture")
    runs.record_step(ws, rid, "human_review", "completed")


def test_qualitative_run_hard_gates_and_hash(ws, monkeypatch):
    run = _start(ws)
    rid = run["run_id"]
    context = _context(ws, run)
    output = _output(ws, run, json.dumps(DECISION))
    blocked = _submit(ws, rid, "review_gate", "review", _review(context, output, blockers=1))
    assert blocked["outcome"] == "rejected"
    with pytest.raises(ValueError, match="Earlier workflow steps"):
        runs.record_step(ws, rid, "human_review", "started")
    payload = _review(context, output)
    wrong = {**payload, "context_refs": [{"artifact_id": context["artifact_id"], "sha256": "0" * 64}]}
    assert _submit(ws, rid, "review_gate", "review", wrong)["outcome"] == "rejected"
    accepted = _submit(ws, rid, "review_gate", "review", payload)
    assert accepted["outcome"] == "accepted"
    with pytest.raises(ValueError, match="unfinished steps"):
        runs.finish_run(ws, rid, "completed")
    _approve(ws, rid, monkeypatch)
    path = ws / output["output_ref"]
    original = path.read_bytes()
    path.write_bytes(original + b" ")
    with pytest.raises(ValueError, match="changed"):
        runs.finish_run(ws, rid, "completed")
    path.write_bytes(original)
    assert runs.finish_run(ws, rid, "completed")["status"] == "completed"
    assert not (ws / ".wbo" / "learning-candidates").exists()


def _register_sample(ws):
    source_path = ws / "inbox" / "sample.csv"
    source_path.write_text("item,amount\nA,12\nB,8\n", encoding="utf-8")
    ing = ingest_source(ws, source_path)
    src = find_source(load_registry(ws), ing["source_id"])
    assert src is not None
    version = find_version(src, ing["source_sha256"])
    assert version is not None
    return ing, [reference(src, version)]


@pytest.mark.parametrize("numeric", [False, True], ids=["qualitative", "numeric"])
def test_review_requires_same_run_output_path_and_hash(ws, numeric):
    run = _start(ws, numeric=numeric)
    rid = run["run_id"]
    context = _context(ws, run)
    refs = _register_sample(ws)[1] if numeric else []
    deliverable = "# Synthetic report\n\nTotal: 20 yuan\n" if numeric else json.dumps(DECISION)
    output = _output(ws, run, deliverable)
    review = _review(context, output, numeric, refs)
    stale_values = {
        "deliverable_path": "outputs/runs/another-run/older-draft.md",
        "deliverable_sha256": hashlib.sha256(b"previous draft").hexdigest(),
    }
    for field, value in stale_values.items():
        rejected = _submit(ws, rid, "review_gate", "review", {**review, field: value})
        assert rejected["outcome"] == "rejected"
        assert not rejected["artifacts"]
        assert [(item["code"], item["field"]) for item in rejected["issues"]] == [
            ("OUTPUT_REF_MISMATCH", field),
        ]
        with pytest.raises(ValueError, match="Earlier workflow steps"):
            runs.record_step(ws, rid, "human_review", "started")

    path = ws / output["output_ref"]
    original = path.read_bytes()
    path.write_bytes(original + b"\n")
    rejected = _submit(ws, rid, "review_gate", "review", review)
    assert rejected["outcome"] == "rejected"
    assert rejected["issues"][0]["code"] == "OUTPUT_CHANGED"
    path.write_bytes(original)
    assert _submit(ws, rid, "review_gate", "review", review)["outcome"] == "accepted"
    assert runs.next_run_step(ws, rid)["step_id"] == "human_review"


@pytest.mark.parametrize(("payload", "problem"), [
    ('{"scope":', "Invalid JSON output"),
    ("[]", "root must be an object"),
    (json.dumps({key: value for key, value in DECISION.items() if key != "conclusion"}), "conclusion"),
    (json.dumps({**DECISION, "evidence": "not an array"}), "evidence"),
], ids=["malformed", "non-object", "missing-field", "incorrect-type"])
def test_qualitative_output_requires_valid_json_before_review(ws, payload, problem):
    run = _start(ws)
    rid = run["run_id"]
    _context(ws, run)
    output_step = runs.next_run_step(ws, rid)
    assert output_step["step_id"] == "deliver_output"
    assert output_step["required_json_fields"]["conclusion"] == "string"
    output_path = ws / output_step["output_path"]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    runs.record_step(ws, rid, "deliver_output", "started")
    output_path.write_text(payload, encoding="utf-8")
    with pytest.raises(ValueError, match=problem):
        runs.record_step(ws, rid, "deliver_output", "completed")
    assert runs.next_run_step(ws, rid)["state"] == "started"
    with pytest.raises(ValueError, match="Earlier workflow steps"):
        runs.record_step(ws, rid, "review_gate", "started")

    valid_bytes = json.dumps(DECISION).encode("utf-8") + b"\r\n"
    output_path.write_bytes(valid_bytes)
    completed = runs.record_step(ws, rid, "deliver_output", "completed")
    assert completed["output_sha256"] == hashlib.sha256(valid_bytes).hexdigest()
    assert runs.next_run_step(ws, rid)["step_id"] == "review_gate"


def test_numeric_report_rejects_wrong_figures_and_requires_reapproval(ws, monkeypatch):
    ing, refs = _register_sample(ws)
    run = _start(ws, numeric=True)
    rid = run["run_id"]
    context = _context(ws, run)
    output = _output(ws, run, "# Synthetic report\n\nTotal: 25 yuan\n")
    manifest = ws / run["resolved_numeric_manifests"]["deliver_output"]
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(yaml.safe_dump({
        "schema_version": 1, "report": {"path": output["output_ref"]},
        "sources": {"sample": {"source_id": ing["source_id"], "version": ing["source_sha256"]}},
        "checks": [{"id": "total", "target": {"anchor": "Total: "}, "unit": "yuan",
                    "inputs": {"x": {"source": "sample", "column": "amount", "aggregation": "sum"}},
                    "formula": "x", "decimals": 0}],
    }), encoding="utf-8")
    # A false self-reported preflight cannot bypass final WBO numeric verification.
    bad_ref = [{**refs[0], "version": "0" * 64}]
    assert _submit(ws, rid, "review_gate", "review", _review(context, output, True, bad_ref))["outcome"] == "rejected"
    assert _submit(ws, rid, "review_gate", "review", _review(context, output, True, refs))["outcome"] == "accepted"
    _approve(ws, rid, monkeypatch)
    with pytest.raises(ValueError, match="Value mismatch"):
        runs.finish_run(ws, rid, "completed")
    # Core recovery invalidates downstream review and approval. The plugin instructs
    # Agents to restart for substantive revisions; this tests Core recovery mechanics.
    restarted = runs.record_step(ws, rid, "deliver_output", "started")
    assert set(restarted["invalidated_steps"]) == {"review_gate", "human_review"}
    (ws / output["output_ref"]).write_text("# Synthetic report\n\nTotal: 20 yuan\n", encoding="utf-8")
    output = runs.record_step(ws, rid, "deliver_output", "completed")
    with pytest.raises(ValueError, match="Earlier workflow steps"):
        runs.record_step(ws, rid, "human_review", "started")
    assert _submit(ws, rid, "review_gate", "review", _review(context, output, True, refs))["outcome"] == "accepted"
    _approve(ws, rid, monkeypatch)
    done = runs.finish_run(ws, rid, "completed")
    assert done["numeric_verifications"]["deliver_output"]["report_sha256"] == output["output_sha256"]


def test_output_ref_workflow_validation(ws):
    workflow = load_workflow(PACKAGE / "workflows" / "learning-cycle.yaml")
    output = next(step for step in workflow["steps"] if step["id"] == "deliver_output")
    output["required"] = False
    errors = validate_workflow(workflow, ws, plugin_id=PID)
    assert any("output_ref must specify an earlier required output" in error for error in errors)

    output["required"] = True
    output["required_json_fields"]["scope"] = "unknown-type"
    errors = validate_workflow(workflow, ws, plugin_id=PID)
    assert any("required_json_fields must map JSON field names" in error for error in errors)


def test_policy_routes_are_explicit(ws):
    policy = {"require_numeric_checks_for_outputs": True, "require_authoritative_metrics_for_outputs": True}
    for name in ("learning-cycle.yaml", "learning-cycle-report.yaml"):
        data = load_workflow(PACKAGE / "workflows" / name)
        assert validate_workflow(data, ws, plugin_id=PID, workspace_policy=policy) == []
    numeric = load_workflow(PACKAGE / "workflows" / "learning-cycle-report.yaml")
    deliver = next(s for s in numeric["steps"] if s["id"] == "deliver_output")
    deliver.pop("require_numeric_check")
    assert any("requires numeric_manifest" in err for err in validate_workflow(numeric, ws, plugin_id=PID, workspace_policy=policy))
