import json
import subprocess
from pathlib import Path

import pytest

from wbo import kc
from wbo.cli import main
from wbo.workspace import init_workspace

def test_correction_only_writes_existing_knowledge_notes(tmp_path,monkeypatch):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    original=workspace/"materials"/"original.md";original.write_text("old source",encoding="utf-8")
    raw=workspace/"raw"/"source.md";raw.write_text("old raw",encoding="utf-8")
    note=workspace/"wiki"/"concepts"/"note.md";note.write_text("# old claim",encoding="utf-8")
    monkeypatch.setattr(kc,"script_path",lambda _:"mock.py")
    def fake_run(command,**kwargs):
        staging=Path(command[command.index("--vault-path")+1])
        assert staging!=workspace
        assert not (staging/"materials").exists()
        assert not (staging/"raw").exists()
        (staging/"wiki"/"concepts"/"note.md").write_text("# revised claim",encoding="utf-8")
        (staging/"raw").mkdir()
        (staging/"raw"/"source.md").write_text("bad write",encoding="utf-8")
        return subprocess.CompletedProcess(command,0,json.dumps({"applied":True}),"")
    monkeypatch.setattr(kc.subprocess,"run",fake_run)
    code,result=kc.correct_workspace(workspace,"revised",stale="old",apply=True)
    assert code==0 and result["wbo_applied_files"]==["wiki/concepts/note.md"]
    assert note.read_text(encoding="utf-8")=="# revised claim"
    assert (workspace/result["wbo_backup_path"]/"concepts"/"note.md").read_text(encoding="utf-8")=="# old claim"
    assert original.read_text(encoding="utf-8")=="old source"
    assert raw.read_text(encoding="utf-8")=="old raw"
    with pytest.raises(ValueError):
        kc.correct_workspace(workspace,"x",stale="y",target="materials/original.md",apply=True)

def test_protected_source_summary_aborts_all_writes(tmp_path,monkeypatch):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    summary=workspace/"wiki"/"sources"/"evidence.md";summary.write_text("source evidence",encoding="utf-8")
    note=workspace/"wiki"/"concepts"/"note.md";note.write_text("old claim",encoding="utf-8")
    monkeypatch.setattr(kc,"script_path",lambda _:"mock.py")
    def fake_run(command,**kwargs):
        stage=Path(command[command.index("--vault-path")+1])
        (stage/"wiki"/"sources"/"evidence.md").write_text("bad",encoding="utf-8")
        (stage/"wiki"/"concepts"/"note.md").write_text("new claim",encoding="utf-8")
        return subprocess.CompletedProcess(command,0,json.dumps({"applied":True}),"")
    monkeypatch.setattr(kc.subprocess,"run",fake_run)
    with pytest.raises(RuntimeError,match="protected"):
        kc.correct_workspace(workspace,"new",stale="old",apply=True)
    assert summary.read_text(encoding="utf-8")=="source evidence"
    assert note.read_text(encoding="utf-8")=="old claim"

def test_invalid_workflow_is_rejected_by_both_commands(tmp_path,monkeypatch,capsys):
    workspace=tmp_path/"workspace";init_workspace(workspace)
    (workspace/"workflows"/"bad.yaml").write_text("bad: [",encoding="utf-8")
    monkeypatch.setenv("WBO_WORKSPACE",str(workspace))
    assert main(["workflows","validate"])==1
    capsys.readouterr()
    assert main(["validate"])==1

def test_real_upstream_correction_preview_and_apply(tmp_path):
    from wbo.kc import correct_workspace
    workspace=tmp_path/"workspace";init_workspace(workspace)
    note=workspace/"wiki"/"concepts"/"capacity.md"
    note.write_text("""---
title: Capacity Plan
type: concept
status: active
description: Current capacity definition
sources: []
---
# Capacity Plan

## Facts

The active capacity is 10 units.
""",encoding="utf-8")
    original=note.read_text(encoding="utf-8")
    code,preview=correct_workspace(
        workspace,
        "The active capacity is now 20 units.",
        stale="The active capacity is 10 units.",
        target="wiki/concepts/capacity.md",
        replacement="The active capacity is 20 units.",
        apply=False,
    )
    assert code==0,preview
    assert note.read_text(encoding="utf-8")==original
    code,result=correct_workspace(
        workspace,
        "The active capacity is now 20 units.",
        stale="The active capacity is 10 units.",
        target="wiki/concepts/capacity.md",
        replacement="The active capacity is 20 units.",
        apply=True,
    )
    assert code==0,result
    assert result["wbo_applied_files"]==["wiki/concepts/capacity.md"]
    assert "The active capacity is 20 units." in note.read_text(encoding="utf-8")
    assert "The active capacity is 10 units." not in note.read_text(encoding="utf-8")
    backup=workspace/result["wbo_backup_path"]/"concepts"/"capacity.md"
    assert backup.read_text(encoding="utf-8")==original
