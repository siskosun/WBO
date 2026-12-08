import hashlib
import yaml
from wbo.cli import main
from wbo.report_validation import validate_report_numbers
from wbo.ingest import ingest_source
from wbo.workspace import init_workspace


def _setup(tmp_path):
    workspace=tmp_path/"workspace"
    init_workspace(workspace)
    incoming=workspace/"inbox"/"metrics.csv"
    incoming.write_text("metric,value\nspend,12345\nregistrations,1000\n",encoding="utf-8")
    receipt=ingest_source(workspace,incoming)
    archived=receipt["material_path"]
    data=workspace/archived
    report=workspace/"outputs"/"report.md"
    report.parent.mkdir(parents=True,exist_ok=True)
    report.write_text("# Acquisition\n\n注册单价：12.35元/注册\n",encoding="utf-8")
    spec={
        "schema_version":1,
        "report":"outputs/report.md",
        "inputs":{
            "spend":{"path":archived,"sha256":hashlib.sha256(data.read_bytes()).hexdigest(),"locator":{"row":1,"column":"value"}},
            "registrations":{"path":archived,"sha256":hashlib.sha256(data.read_bytes()).hexdigest(),"locator":{"row":2,"column":"value"}}
        },
        "checks":[{
            "id":"registration-cpa",
            "expression":"spend / registrations",
            "unit":"元/注册",
            "decimals":2,
            "expected_display":"12.35",
            "report_anchor":"注册单价：12.35元/注册"
        }]
    }
    spec_path=workspace/"outputs"/"report-check.yaml"
    spec_path.write_text(yaml.safe_dump(spec,allow_unicode=True,sort_keys=False),encoding="utf-8")
    return workspace,data,report,spec_path


def test_report_number_check_compares_source_formula_and_rendered_report(tmp_path):
    workspace,_,_,spec=_setup(tmp_path)
    result=validate_report_numbers(workspace,"outputs/report-check.yaml")
    assert result["ok"],result
    assert result["passed"]==1
    assert result["checks"][0]["calculated"]=="12.345"


def test_report_number_check_catches_manual_copy_error(tmp_path):
    workspace,_,report,spec=_setup(tmp_path)
    report.write_text("# Acquisition\n\n注册单价：12.36元/注册\n",encoding="utf-8")
    result=validate_report_numbers(workspace,"outputs/report-check.yaml")
    assert not result["ok"]
    assert any("report_anchor must occur exactly once" in error for error in result["checks"][0]["errors"])


def test_report_number_check_rejects_stale_source_hash(tmp_path):
    workspace,data,_,spec=_setup(tmp_path)
    data.write_text("metric,value\nspend,12346\nregistrations,1000\n",encoding="utf-8")
    result=validate_report_numbers(workspace,"outputs/report-check.yaml")
    assert not result["ok"]
    assert "hash mismatch" in result["input_errors"]["spend"].lower()


def test_report_number_check_requires_exact_numeric_token(tmp_path):
    workspace,_,report,spec=_setup(tmp_path)
    anchor="注册单价：112.35元/注册"
    report.write_text("# Acquisition\n\n"+anchor+"\n",encoding="utf-8")
    content=yaml.safe_load(spec.read_text(encoding="utf-8"))
    content["checks"][0]["report_anchor"]=anchor
    spec.write_text(yaml.safe_dump(content,allow_unicode=True,sort_keys=False),encoding="utf-8")
    result=validate_report_numbers(workspace,"outputs/report-check.yaml")
    assert not result["ok"]
    assert any("must contain expected_display exactly once as a numeric token" in error for error in result["checks"][0]["errors"])


def test_report_number_check_rejects_arbitrary_code(tmp_path):
    workspace,_,_,spec=_setup(tmp_path)
    data=yaml.safe_load(spec.read_text(encoding="utf-8"))
    data["checks"][0]["expression"]="__import__('os').system('whoami')"
    spec.write_text(yaml.safe_dump(data,allow_unicode=True,sort_keys=False),encoding="utf-8")
    result=validate_report_numbers(workspace,"outputs/report-check.yaml")
    assert not result["ok"]
    assert any("unsupported expression element" in error for error in result["checks"][0]["errors"])


def test_report_number_cli_returns_failure_for_invalid_report(tmp_path,monkeypatch,capsys):
    workspace,_,report,spec=_setup(tmp_path)
    report.write_text("注册单价：12.36元/注册",encoding="utf-8")
    monkeypatch.setenv("WBO_WORKSPACE",str(workspace))
    assert main(["report","validate","outputs/report-check.yaml"])==1
    assert '"ok": false' in capsys.readouterr().out


def test_report_number_check_rejects_unregistered_inbox_source(tmp_path):
    import hashlib
    workspace,data,report,spec=_setup(tmp_path)
    incoming=workspace/"inbox"/"metrics.csv"
    content=yaml.safe_load(spec.read_text(encoding="utf-8"))
    content["inputs"]["spend"]["path"]="inbox/metrics.csv"
    content["inputs"]["spend"]["sha256"]=hashlib.sha256(incoming.read_bytes()).hexdigest()
    spec.write_text(yaml.safe_dump(content,allow_unicode=True,sort_keys=False),encoding="utf-8")
    result=validate_report_numbers(workspace,"outputs/report-check.yaml")
    assert not result["ok"]
    assert "not a registered WBO source" in result["input_errors"]["spend"]


def test_report_number_check_detects_wrong_expected_rounding(tmp_path):
    workspace,data,report,spec=_setup(tmp_path)
    content=yaml.safe_load(spec.read_text(encoding="utf-8"))
    content["checks"][0]["expected_display"]="12.34"
    content["checks"][0]["report_anchor"]="注册单价：12.34元/注册"
    report.write_text("# Acquisition\\n\\n注册单价：12.34元/注册\\n",encoding="utf-8")
    spec.write_text(yaml.safe_dump(content,allow_unicode=True,sort_keys=False),encoding="utf-8")
    result=validate_report_numbers(workspace,"outputs/report-check.yaml")
    assert not result["ok"]
    assert any("formula gives 12.35" in error for error in result["checks"][0]["errors"])


def test_report_anchor_can_include_numeric_metric_labels(tmp_path):
    workspace,data,report,spec=_setup(tmp_path)
    report.write_text("# Acquisition\n\nD30 cohort registration CPA：12.35元/注册\n",encoding="utf-8")
    content=yaml.safe_load(spec.read_text(encoding="utf-8"))
    content["checks"][0]["report_anchor"]="D30 cohort registration CPA：12.35元/注册"
    spec.write_text(yaml.safe_dump(content,allow_unicode=True,sort_keys=False),encoding="utf-8")
    result=validate_report_numbers(workspace,"outputs/report-check.yaml")
    assert result["ok"],result
