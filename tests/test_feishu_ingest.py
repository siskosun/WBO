import importlib.util
import json
import subprocess

import pytest

from wbo.source_registry import load_registry
from wbo.workspace import init_workspace


DOC = "https://tenant.feishu.cn/docx/demodoc"
WIKI = "https://tenant.feishu.cn/wiki/demowiki"


@pytest.fixture
def workspace_and_helper(tmp_path):
    workspace = tmp_path / "ws"
    init_workspace(workspace)
    script = workspace / "skills/material-ingest/scripts/register_feishu.py"
    spec = importlib.util.spec_from_file_location("register_feishu", script)
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    return workspace, helper


def feishu_response(revision, body):
    return {
        "ok": True,
        "identity": "user",
        "data": {"document": {
            "document_id": "demodoc",
            "revision_id": revision,
            "content": body,
            "reference_map": {"comments": {"c1": {"data": "example"}}},
        }},
    }


def test_agent_ingests_feishu_link_and_keeps_revisions(workspace_and_helper, monkeypatch, capsys):
    workspace, helper = workspace_and_helper
    first = feishu_response(12, "# Sample\r\n\r\nAmount: 12.\r\n")
    revised = feishu_response(13, "# Sample\n\nAmount: 18.\n")
    reverted = feishu_response(14, first["data"]["document"]["content"])
    replies = iter((first, first, revised, reverted))
    observed_links = []

    monkeypatch.setattr(helper.shutil, "which", lambda name: "lark-cli" if name == "lark-cli" else None)

    def fetch(args, *, capture_output, timeout, check):
        assert args[:6] == ["lark-cli", "docs", "+fetch", "--as", "user", "--doc"]
        assert args[7:] == ["--doc-format", "markdown", "--scope", "full"]
        assert capture_output and timeout > 0 and not check
        observed_links.append(args[6])
        return subprocess.CompletedProcess(args, 0, json.dumps(next(replies)).encode("utf-8"))

    monkeypatch.setattr(helper.subprocess, "run", fetch)

    def register(link):
        assert helper.main(["--doc", link, "-w", str(workspace)]) == 0
        output = capsys.readouterr()
        assert not output.err
        return json.loads(output.out)

    initial = register(DOC + "?from=share#selection")
    archive = workspace / initial["material_path"]
    capture = workspace / initial["feishu_capture_path"]
    saved = archive.read_bytes()
    assert saved.endswith(first["data"]["document"]["content"].encode("utf-8"))
    capture_data = capture.read_bytes()
    assert json.loads(capture_data)["response"] == first
    assert initial["origin"]["revision_id"] == 12

    repeated = register(WIKI)
    assert repeated["status"] == "unchanged"
    assert repeated["origin"]["url"] == DOC
    assert repeated["requested_url"] == WIKI
    assert repeated["source_sha256"] == initial["source_sha256"]
    assert repeated["feishu_capture_path"] == initial["feishu_capture_path"]
    assert capture.read_bytes() == capture_data

    updated = register(WIKI)
    latest = register(DOC)
    assert observed_links == [DOC, WIKI, WIKI, DOC]
    assert initial["source_id"] == repeated["source_id"] == updated["source_id"] == latest["source_id"]
    assert len({initial["source_sha256"], updated["source_sha256"], latest["source_sha256"]}) == 3
    assert archive.read_bytes() == saved
    assert (workspace / latest["material_path"]).read_bytes().endswith(first["data"]["document"]["content"].encode("utf-8"))
    sources = load_registry(workspace)["sources"]
    assert len(sources) == 1 and len(sources[0]["versions"]) == 3
    assert sources[0]["latest_version"] == latest["source_sha256"]


@pytest.mark.parametrize("bad_link", [
    "http://tenant.feishu.cn/docx/demodoc",
    "https://feishu.cn.example.org/docx/demodoc",
    "https://user@tenant.feishu.cn/docx/demodoc",
    "https://tenant.feishu.cn/sheets/demodoc",
])
def test_feishu_registration_rejects_unsupported_links(workspace_and_helper, monkeypatch, capsys, bad_link):
    workspace, helper = workspace_and_helper

    def forbidden_fetch(_url):
        pytest.fail("An unsupported link reached the Feishu CLI")

    monkeypatch.setattr(helper, "fetch_document", forbidden_fetch)
    assert helper.main(["--doc", bad_link, "-w", str(workspace)]) == 2
    assert "HTTPS" in capsys.readouterr().err
    assert load_registry(workspace)["sources"] == []


@pytest.mark.parametrize(("status", "reply", "reason"), [
    (1, {"ok": False}, "read failed"),
    (0, {"ok": False}, "successful document response"),
    (0, feishu_response(12, "\n "), "empty Markdown"),
])
def test_failed_feishu_read_does_not_register_source(workspace_and_helper, monkeypatch, capsys, status, reply, reason):
    workspace, helper = workspace_and_helper
    monkeypatch.setattr(helper.shutil, "which", lambda _name: "lark-cli")
    monkeypatch.setattr(helper.subprocess, "run", lambda *args, **kwargs: subprocess.CompletedProcess(
        [], status, json.dumps(reply).encode("utf-8"), b"internal tool error details",
    ))
    assert helper.main(["--doc", DOC, "-w", str(workspace)]) == 2
    error = capsys.readouterr().err
    assert reason in error and "internal tool error details" not in error
    assert load_registry(workspace)["sources"] == []
    assert not (workspace / "manifests/feishu").exists()
