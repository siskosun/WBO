import yaml
import pytest
from wbo.workspace import init_workspace
from wbo.notes import create_note
from wbo.validate import validate_workspace

def test_create_source_note_with_provenance_and_indexes(tmp_path):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    source=workspace/"materials"/"prior-campaign.md"
    source.write_text("# Prior campaign\nResult notes.",encoding="utf-8")
    result=create_note(workspace,"Prior Campaign Review","source-summary","materials/prior-campaign.md",tags=["campaign","review"])
    note=workspace/result["path"];text=note.read_text(encoding="utf-8")
    frontmatter=text.split("---",2)[1]
    data=yaml.safe_load(frontmatter)
    assert data["type"]=="source-summary"
    assert data["sources"][0]["resource"].startswith("/materials/src-")
    assert data["sources"][0]["version"]==result["source_sha256"]
    assert (workspace/data["sources"][0]["resource"].lstrip("/")).is_file()
    assert result["source_sha256"] is not None
    assert "SHA-256" in text
    assert "## Executive summary" in text
    assert "## Contradictions and alternative explanations" in text
    assert "Prior-Campaign-Review.md" in (workspace/result["index"]).read_text(encoding="utf-8")
    assert result["path"] in (workspace/result["root_index"]).read_text(encoding="utf-8")
    assert validate_workspace(workspace)["ok"]

def test_note_creation_is_additive_and_rejects_external_source(tmp_path):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    create_note(workspace,"Decision One","decision")
    with pytest.raises(FileExistsError):create_note(workspace,"Decision One","decision")
    outside=tmp_path/"outside.md";outside.write_text("outside",encoding="utf-8")
    with pytest.raises(ValueError):create_note(workspace,"External","source-summary",str(outside))
