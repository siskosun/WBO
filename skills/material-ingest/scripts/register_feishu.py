"""Fetch a Feishu document for an explicit Agent ingestion request."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit

from wbo.ingest import ingest_source
from wbo.util import atomic_write_text, file_lock, safe_path, write_json
from wbo.workspace import resolve_workspace


DOC_PATH = re.compile(r"/(?:docx|wiki)/[A-Za-z0-9_-]{1,128}/?")
DOC_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
DOC_DOMAINS = ("feishu.cn", "larksuite.com", "larkoffice.com", "doubao.com")


def document_url(value):
    url = urlsplit(value.strip())
    host = url.hostname or ""
    if (
        url.scheme != "https"
        or url.username is not None or url.password is not None or url.port not in (None, 443)
        or not any(host == suffix or host.endswith("." + suffix) for suffix in DOC_DOMAINS)
        or not DOC_PATH.fullmatch(url.path)
    ):
        raise ValueError("Use a Feishu or Lark HTTPS /docx/ or document /wiki/ link.")
    # Read the whole document and keep only the stable link in provenance.
    return urlunsplit(("https", host, url.path.rstrip("/"), "", ""))


def fetch_document(url):
    command = shutil.which("lark-cli")
    if not command:
        raise RuntimeError("Install lark-cli and sign in with an account that can read the document.")
    args = [
        command, "docs", "+fetch", "--as", "user",
        "--doc", url, "--doc-format", "markdown", "--scope", "full",
    ]
    try:
        result = subprocess.run(args, capture_output=True, timeout=120, check=False)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Feishu document read timed out. Retry the registration.") from exc
    if result.returncode:
        raise RuntimeError(
            f"Feishu document read failed (exit {result.returncode}). Check lark-cli sign-in, the link, and read access."
        )
    try:
        response = json.loads(result.stdout)
    except ValueError as exc:
        raise RuntimeError("lark-cli did not return a valid document response.") from exc
    if not isinstance(response, dict) or response.get("ok") is not True:
        raise RuntimeError("Feishu did not return a successful document response. Check sign-in and read access.")
    data = response.get("data")
    document = data.get("document") if isinstance(data, dict) else None
    if not isinstance(document, dict):
        raise ValueError("The Feishu link must resolve to a cloud document.")
    ident = document.get("document_id")
    revision = document.get("revision_id")
    content = document.get("content")
    if not isinstance(ident, str) or not DOC_ID.fullmatch(ident) or type(revision) is not int or revision < 0:
        raise ValueError("The Feishu response is missing a valid document ID or revision.")
    if not isinstance(content, str) or not content.strip():
        raise ValueError("Feishu returned an empty Markdown document.")
    return response, ident, revision, content


def register_feishu_document(workspace, link):
    url = document_url(link)
    lock_path = safe_path(workspace, ".wbo/feishu-import")
    # Keep the remote read in the same lock as registration. A concurrent Agent
    # reads the current revision after the previous registration has completed.
    with file_lock(lock_path, timeout=180):
        response, ident, revision, content = fetch_document(url)
        key = hashlib.sha256(ident.encode("utf-8")).hexdigest()[:32]
        snapshot = safe_path(workspace, f".wbo/feishu/{key}.md")
        # The revision is part of the snapshot so an official revert still has
        # its own version, while repeated reads of one revision can be reused.
        markdown = f"---\nfeishu_document_id: {json.dumps(ident)}\nfeishu_revision_id: {revision}\n---\n\n{content}"
        digest = hashlib.sha256(markdown.encode("utf-8")).hexdigest()
        capture = safe_path(workspace, f"manifests/feishu/{key}/{digest}.json")
        origin = {
            "url": url,
            "document_id": ident,
            "revision_id": revision,
            "captured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }

        # Preserve captures before registration. Only the source registry and
        # successful ingest receipt indicate that a capture has been registered.
        if capture.exists():
            saved = json.loads(capture.read_text(encoding="utf-8"))
            saved_origin = saved.get("origin") if isinstance(saved, dict) else None
            if (
                not isinstance(saved_origin, dict) or saved.get("source_sha256") != digest
                or saved_origin.get("document_id") != ident or saved_origin.get("revision_id") != revision
            ):
                raise ValueError("Stored Feishu capture does not match the snapshot.")
            origin = saved_origin
        else:
            write_json(capture, {"origin": origin, "source_sha256": digest, "response": response})
        atomic_write_text(snapshot, markdown)
        receipt = ingest_source(workspace, snapshot)
        return {
            **receipt,
            "origin": origin,
            "requested_url": url,
            "feishu_capture_path": capture.relative_to(workspace).as_posix(),
        }


def main(argv=None):
    parser = argparse.ArgumentParser(description="Register a cloud document from an authorized Feishu link.")
    parser.add_argument("--doc", required=True, help="Feishu Docx or document Wiki link")
    parser.add_argument("-w", "--workspace", help="WBO workspace; defaults to WBO_WORKSPACE or the current directory")
    args = parser.parse_args(argv)
    try:
        receipt = register_feishu_document(resolve_workspace(args.workspace), args.doc)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"Feishu ingestion failed: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(receipt, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
