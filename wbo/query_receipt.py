"""Query-file identity receipts. No query execution or external authentication."""
from __future__ import annotations

import json
from pathlib import Path

from .util import sha256_file
from .validation_common import (digest, error, fields, read_manifest, registered_version,
                                result_base, text, workspace_file)


def _json_value(value):
    if value is None or type(value) in (str, int, bool):
        return
    if type(value) is float:
        json.dumps(value, allow_nan=False)
        return
    if isinstance(value, list):
        for item in value:
            _json_value(item)
        return
    if isinstance(value, dict) and all(isinstance(key, str) for key in value):
        for item in value.values():
            _json_value(item)
        return
    raise ValueError("Query parameters must contain JSON-compatible values")


def create_query_receipt(workspace, manifest_path, *, require_pin=False):
    """Recompute local file identities; all execution metadata remains self-reported."""
    workspace = Path(workspace).absolute()
    result = result_base(manifest_path)
    result.update(sql=None, result=None, execution_metadata=None)
    try:
        data, relative, manifest_sha = read_manifest(workspace, manifest_path)
        result.update(manifest=relative, manifest_sha256=manifest_sha)
        fields(data, required=("schema_version", "query", "result"), label="query receipt")
        query = fields(data["query"], required=("sql_path",),
                       optional=("sql_sha256", "parameters", "source_tables", "partitions",
                                 "job_id", "extracted_at"), label="query")
        source = fields(data["result"], required=("source_id", "version"), label="query result")
        record = registered_version(workspace, source["source_id"], source["version"])
        sql_path = workspace_file(workspace, query["sql_path"])
        if sql_path.suffix.lower() != ".sql":
            raise ValueError("query.sql_path must name a SQL file")
        actual_sha = sha256_file(sql_path)
        expected = query.get("sql_sha256")
        if require_pin and expected is None:
            raise ValueError("Required query receipt must pin query.sql_sha256")
        if expected is not None and digest(expected, "sql_sha256") != actual_sha:
            result["status"] = "failed"
            result["errors"].append({"code": "SQL_HASH_MISMATCH", "message": "SQL file hash differs from pin"})
            return result
        metadata = {}
        if "parameters" in query:
            if not isinstance(query["parameters"], dict):
                raise ValueError("query.parameters must be a mapping")
            _json_value(query["parameters"])
            metadata["parameters"] = query["parameters"]
        for key in ("source_tables", "partitions"):
            if key in query:
                if not isinstance(query[key], list):
                    raise ValueError(f"query.{key} must be a list of strings")
                metadata[key] = [text(value, key) for value in query[key]]
        for key in ("job_id", "extracted_at"):
            if key in query:
                metadata[key] = text(query[key], key)
        source_file = workspace_file(workspace, record["original_path"])
        source_sha = sha256_file(source_file)
        if source_sha != record["sha256"] or sha256_file(sql_path) != actual_sha:
            raise ValueError("File changed during receipt verification")
        result.update(ok=True, status="passed",
                      sql={"path": sql_path.relative_to(workspace).as_posix(), "sha256": actual_sha,
                           "pinned": expected is not None, "evidence_level": "wbo_integrity_verified"},
                      result={"source_id": source["source_id"], "version": record["sha256"],
                              "path": record["original_path"], "sha256": source_sha,
                              "ingested_at": record.get("created_at"),
                              "evidence_level": "wbo_integrity_verified"},
                      execution_metadata={"evidence_level": "agent_reported", **metadata},
                      external_execution_verified=False)
        return result
    except Exception as exc:
        return error(result, "INVALID_QUERY_RECEIPT", exc)
