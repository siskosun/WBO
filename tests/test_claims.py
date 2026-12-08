import yaml
from wbo.ingest import ingest_source
from wbo.notes import create_note
from wbo.review import list_reviews
from wbo.validate import validate_workspace
from wbo.workspace import init_workspace

def _note_with_claim(workspace, source_text="## Pricing\nStandard plan costs 120 dollars.\n"):
    source=workspace/"materials"/"pricing.md"
    source.write_text(source_text,encoding="utf-8")
    note=create_note(workspace,"Pricing decision","decision","materials/pricing.md")
    path=workspace/note["path"]
    text=path.read_text(encoding="utf-8")
    data=yaml.safe_load(text.split("---",2)[1])
    body=text.split("---",2)[2]
    ref=note["sources"][0]
    data["claims"]=[{
        "id":"claim-pricing-2026",
        "statement":"Standard plan costs 120 dollars.",
        "status":"current",
        "valid_from":"2026-06-01",
        "recorded_at":"2026-06-03",
        "evidence":[{
            "source_id":ref["id"],
            "version":ref["version"],
            "locator":{"raw_heading":"## Pricing","quote":"Standard plan costs 120 dollars."}
        }]
    }]
    path.write_text("---\n"+yaml.safe_dump(data,allow_unicode=True,sort_keys=False).strip()+"\n---"+body,encoding="utf-8")
    return source,note,path

def test_claim_evidence_is_verified_against_registered_snapshot(tmp_path):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    _,_,path=_note_with_claim(workspace)
    result=validate_workspace(workspace)
    assert result["ok"],result["errors"]

def test_claim_locator_must_match_snapshot_and_supersedes_must_exist(tmp_path):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    _,_,path=_note_with_claim(workspace)
    text=path.read_text(encoding="utf-8")
    data=yaml.safe_load(text.split("---",2)[1])
    body=text.split("---",2)[2]
    data["claims"][0]["evidence"][0]["locator"]["quote"]="Standard plan costs 999 dollars."
    data["claims"][0]["supersedes"]="claim-does-not-exist"
    path.write_text("---\n"+yaml.safe_dump(data,allow_unicode=True,sort_keys=False).strip()+"\n---"+body,encoding="utf-8")
    errors=validate_workspace(workspace)["errors"]
    assert any("does not match the registered extraction snapshot" in item["message"] for item in errors)
    assert any("supersedes unknown claim ID" in item["message"] for item in errors)

def test_review_list_surfaces_claims_affected_by_source_update(tmp_path):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    source,note,path=_note_with_claim(workspace)
    source.write_text("## Pricing\nStandard plan costs 150 dollars.\n",encoding="utf-8")
    ingest_source(workspace,source)
    pending=next(item for item in list_reviews(workspace)["pending_review"] if item["note"]==note["path"])
    assert pending["affected_claims"]==[{"id":"claim-pricing-2026","statement":"Standard plan costs 120 dollars."}]

def test_claim_requires_recorded_at_and_rejects_supersedes_cycles(tmp_path):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    _,_,path=_note_with_claim(workspace)
    text=path.read_text(encoding="utf-8")
    data=yaml.safe_load(text.split("---",2)[1])
    body=text.split("---",2)[2]
    current=data["claims"][0]
    current.pop("recorded_at")
    current["supersedes"]="claim-pricing-old"
    old=dict(current)
    old.update({"id":"claim-pricing-old","status":"superseded","valid_from":"2025-01-01","valid_to":"2026-05-31","recorded_at":"2025-01-01","supersedes":"claim-pricing-2026"})
    data["claims"].append(old)
    path.write_text("---\n"+yaml.safe_dump(data,allow_unicode=True,sort_keys=False).strip()+"\n---"+body,encoding="utf-8")
    errors=validate_workspace(workspace)["errors"]
    assert any("requires recorded_at" in item["message"] for item in errors)
    assert any("supersedes cycle" in item["message"] for item in errors)
