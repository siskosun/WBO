"""Delimited table reading shared by report checks and action artifacts."""

import codecs
import csv
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .source_registry import find_source, find_version, load_registry, verify_version
from .util import safe_path, sha256_file

MAX_FILE_BYTES = 100 * 1024 * 1024


def _canonical_encoding(encoding):
    if not isinstance(encoding, str) or not encoding.strip():
        raise ValueError("CSV encoding must be a non-empty string")
    try:
        return codecs.lookup(encoding.strip()).name
    except LookupError:
        raise ValueError(f"Unsupported CSV encoding: {encoding!r}") from None


def read_delimited_table(path, *, encoding="utf-8-sig", delimiter=",", strict=False):
    if not isinstance(delimiter, str) or len(delimiter) != 1:
        raise ValueError(f"Invalid CSV encoding or delimiter for {path.name}")
    encoding = _canonical_encoding(encoding)

    with path.open("r", encoding=encoding, newline="") as handle:
        reader = csv.reader(handle, delimiter=delimiter, strict=True)
        try:
            headers = next(reader)
        except csv.Error as exc:
            raise ValueError(f"Malformed delimited source {path.name}: {exc}") from None
        except StopIteration:
            raise ValueError(f"Source file is empty: {path.name}") from None
        if not strict:
            headers = [item.strip() for item in headers]
        if not headers or any(not item.strip() for item in headers) or len(headers) != len(set(headers)):
            raise ValueError(f"Source has empty or duplicate column names: {path.name}")

        rows = []
        try:
            for line_number, values in enumerate(reader, start=2):
                # csv.reader returns [] for a physically blank line. A delimiter-only
                # record has the declared number of empty fields and remains evidence.
                if not values:
                    continue
                if len(values) != len(headers):
                    raise ValueError(f"Row {line_number} has {len(values)} fields; expected {len(headers)}")
                rows.append(dict(zip(headers, values)))
        except csv.Error as exc:
            raise ValueError(f"Malformed delimited source {path.name}: {exc}") from None

    return headers, rows


def filter_text(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, (float, Decimal)):
        try:
            number = Decimal(str(value))
            if not number.is_finite():
                return str(value).strip()
            rendered = format(number, "f")
            if "." in rendered:
                rendered = rendered.rstrip("0").rstrip(".")
            return "0" if rendered in {"", "-0"} else rendered
        except InvalidOperation:
            pass
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return str(value).strip()


def read_table(path, config):
    suffix = path.suffix.lower()
    if suffix in {".csv", ".tsv"}:
        return read_delimited_table(
            path,
            encoding=config.get("encoding", "utf-8-sig"),
            delimiter=config.get("delimiter", "\t" if suffix == ".tsv" else ","),
        )

    if suffix in {".xlsx", ".xlsm"}:
        try:
            from openpyxl import load_workbook
            from openpyxl.utils import get_column_letter
        except ImportError:
            raise RuntimeError('Reading Excel sources requires: pip install "wanba-business-os[extract]"') from None
        workbook = load_workbook(path, read_only=True, data_only=True)
        try:
            sheet_name = config.get("sheet")
            if not isinstance(sheet_name, str) or not sheet_name.strip():
                raise ValueError(f"XLSX source {path.name} must explicitly name a worksheet")
            if sheet_name:
                if sheet_name not in workbook.sheetnames:
                    raise ValueError(f"Worksheet not found in {path.name}: {sheet_name}")
                sheet = workbook[sheet_name]
            else:
                sheet = workbook.active
            iterator = sheet.iter_rows(values_only=True)
            try:
                first = next(iterator)
            except StopIteration:
                raise ValueError(f"Worksheet is empty: {path.name}:{sheet.title}") from None
            headers = [str(item).strip() if item is not None else "" for item in first]
            while headers and not headers[-1]:
                headers.pop()
            if not headers or any(not item for item in headers) or len(headers) != len(set(headers)):
                raise ValueError(f"Worksheet has empty or duplicate column names: {path.name}:{sheet.title}")
            rows = []
            for row_number, values in enumerate(iterator, start=2):
                values = list(values)
                overflow = values[len(headers):]
                for column_number, item in enumerate(overflow, start=len(headers) + 1):
                    if item is not None and str(item).strip():
                        cell = f"{get_column_letter(column_number)}{row_number}"
                        raise ValueError(
                            f"Worksheet has data outside declared header columns at {path.name}:{sheet.title}!{cell}"
                        )
                values = values[:len(headers)]
                if not values or all(item is None or str(item).strip() == "" for item in values):
                    continue
                values.extend([None] * (len(headers) - len(values)))
                rows.append(dict(zip(headers, values)))
            return headers, rows
        finally:
            workbook.close()

    raise ValueError(f"Unsupported source format: {suffix or '(no extension)'}; use CSV, TSV or XLSX")


def table_view(path, config):
    """Describe the actual parsing options, not just the file's identity."""
    suffix = path.suffix.lower()
    if suffix in {".csv", ".tsv"}:
        return {"format": suffix[1:], "encoding": _canonical_encoding(config.get("encoding", "utf-8-sig")),
                "delimiter": config.get("delimiter", "\t" if suffix == ".tsv" else ",")}
    return {"format": suffix[1:], "sheet": config.get("sheet")}


def load_source(workspace, source_id, config):
    if not isinstance(config, dict):
        raise ValueError(f"Source {source_id!r} must be a mapping")
    if "source_id" in config or "version" in config:
        reg_source_id = config.get("source_id")
        reg_version = config.get("version")
        if not isinstance(reg_source_id, str) or not reg_source_id.strip() or not isinstance(reg_version, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", reg_version):
            raise ValueError(f"Source {source_id!r} must define valid source_id and 64-hex version")
        reg_version = reg_version.lower()
        registry = load_registry(workspace)
        src_record = find_source(registry, reg_source_id)
        if src_record is None:
            raise ValueError(f"Source {source_id!r} references unknown registered source_id: {reg_source_id!r}")
        ver_record = find_version(src_record, reg_version)
        if ver_record is None:
            raise ValueError(f"Source {source_id!r} references unknown version {reg_version[:12]} for {reg_source_id}")
        ver_errors = verify_version(workspace, ver_record)
        if ver_errors:
            raise ValueError("; ".join(ver_errors))
        archived_rel = ver_record["original_path"]
        path = safe_path(workspace, archived_rel)
        if "path" in config and config["path"] is not None:
            if not isinstance(config["path"], str) or Path(config["path"]).is_absolute():
                raise ValueError(f"Source {source_id!r} path must be workspace-relative")
            if safe_path(workspace, Path(config["path"])).resolve() != path.resolve():
                raise ValueError(
                    f"Source {source_id!r} path {config['path']!r} does not match registered version path {archived_rel!r}"
                )
        if config.get("sha256") is not None:
            if not isinstance(config["sha256"], str) or config["sha256"].lower() != reg_version:
                raise ValueError(f"Source {source_id!r} sha256 does not match registered version {reg_version}")
        if path.stat().st_size > MAX_FILE_BYTES:
            raise ValueError(f"Source file exceeds {MAX_FILE_BYTES // (1024 * 1024)} MB: {archived_rel}")
        headers, rows = read_table(path, config)
        if sha256_file(path) != reg_version:
            raise ValueError(f"Source changed during reading: {archived_rel}")
        return {
            "path": archived_rel,
            "sha256": reg_version,
            "pinned": True,
            "registry_source_id": reg_source_id,
            "registry_version": reg_version,
            "headers": headers,
            "rows": rows,
            "table_view": table_view(path, config),
        }

    if not isinstance(config.get("path"), str):
        raise ValueError(f"Source {source_id!r} must define a workspace-relative path or registered source_id+version")
    raw_path = Path(config["path"])
    if raw_path.is_absolute():
        raise ValueError(f"Source {source_id!r} path must be workspace-relative")
    path = safe_path(workspace, raw_path)
    if not path.is_file():
        raise ValueError(f"Source file does not exist: {config['path']}")
    if path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError(f"Source file exceeds {MAX_FILE_BYTES // (1024 * 1024)} MB: {config['path']}")
    digest = sha256_file(path)
    expected_digest = config.get("sha256")
    if expected_digest is not None:
        if not isinstance(expected_digest, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", expected_digest):
            raise ValueError(f"Source {source_id!r} has an invalid SHA-256 pin")
        if digest.lower() != expected_digest.lower():
            raise ValueError(f"Source hash mismatch for {config['path']}: expected {expected_digest}, got {digest}")
    headers, rows = read_table(path, config)
    if sha256_file(path) != digest:
        raise ValueError(f"Source changed during reading: {config['path']}")
    return {"path": config["path"], "sha256": digest, "pinned": expected_digest is not None, "headers": headers, "rows": rows, "table_view": table_view(path, config)}


