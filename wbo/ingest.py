from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime,timezone
from pathlib import Path

from .kc import script_path
from .manifest import scan_sources
from .source_registry import find_source,find_version,identify,load_registry,registry_path,save_registry,verify_version,possible_source_matches
from .util import file_lock,safe_path,sha256_file
from .resources import KNOWLEDGE_COMPILER_COMMIT

SUPPORTED={".pdf",".pptx",".docx",".xlsx",".csv",".md",".txt"}
KC_PIN=KNOWLEDGE_COMPILER_COMMIT
WINDOWS_MAX_PATH = 260

def _now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()

def _extractor_id(suffix):
    return "verbatim-v1" if suffix in {".md", ".txt"} else "kc-" + KC_PIN[:12]


def _record(workspace,payload):
    path=safe_path(workspace,"manifests/ingest-history.jsonl")
    path.parent.mkdir(parents=True,exist_ok=True)
    with file_lock(path):
        with path.open("a",encoding="utf-8",newline="\n") as handle:
            handle.write(json.dumps(payload,ensure_ascii=False)+"\n")
            handle.flush()
            os.fsync(handle.fileno())

def _original_path(workspace,source):
    path=Path(source).expanduser()
    if not path.is_absolute():
        workspace_candidate=safe_path(workspace,path)
        path=workspace_candidate if workspace_candidate.exists() else path.absolute()
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"Source must be an existing local file: {path}")
    if path.is_symlink():raise ValueError("Symbolic-link sources are not accepted.")
    if path.is_relative_to(workspace):path=safe_path(workspace,path)
    return path.resolve()

def _windows_long_paths_disabled():
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\FileSystem") as key:
            enabled, _ = winreg.QueryValueEx(key, "LongPathsEnabled")
    except FileNotFoundError:
        return True
    except OSError:
        return False
    return enabled != 1


def _exceeds_windows_path_limit(path):
    value = os.fspath(path)
    return not value.startswith("\\\\?\\") and len(value.encode("utf-16-le", "surrogatepass")) // 2 >= WINDOWS_MAX_PATH


def _check_archive_paths(workspace, paths):
    if not _windows_long_paths_disabled():
        return
    for path in paths:
        if _exceeds_windows_path_limit(path):
            relative = path.relative_to(workspace).as_posix()
            raise ValueError(f"Windows path limit reached for {relative}. Use a shorter WBO workspace path and retry.")


def _archive_error(exc):
    winerror = getattr(exc, "winerror", None)
    filename = getattr(exc, "filename", None)
    if winerror == 206 or (winerror in (2, 3) and filename and _exceeds_windows_path_limit(filename)):
        return ValueError(f"Windows path limit while archiving: {exc}. Use a shorter WBO workspace path and retry.")
    return exc


def _store_original(workspace,original,source_id,digest,suffix):
    target=safe_path(workspace,f"materials/{source_id}/versions/{digest}/original{suffix}")
    _check_archive_paths(workspace, (target,))
    target.parent.mkdir(parents=True,exist_ok=True)
    if target.exists():
        if not target.is_file() or sha256_file(target)!=digest:
            raise ValueError(f"Stored original hash mismatch: {target.relative_to(workspace)}")
        return target
    fd,name=tempfile.mkstemp(prefix=".wbo-",dir=target.parent);os.close(fd)
    stage=Path(name)
    try:
        shutil.copy2(original,stage)
        if sha256_file(stage)!=digest or sha256_file(original)!=digest:
            raise ValueError("Original changed during ingestion")
        if target.exists():raise ValueError("Original archive path appeared during ingestion")
        stage.rename(target)
    finally:stage.unlink(missing_ok=True)
    return target

def _extract(workspace,material,display_name,source_id,digest,suffix,max_rows,timeout):
    started=time.monotonic()
    raw_root=safe_path(workspace,f"raw/{source_id}/versions/{digest}")
    options={"max_rows":max_rows}
    extractor=_extractor_id(suffix)
    extraction_id=extractor+"-"+uuid.uuid4().hex[:12]
    target=safe_path(workspace,raw_root/extraction_id)
    _check_archive_paths(workspace, (target,))
    raw_root.mkdir(parents=True,exist_ok=True)
    runtime=safe_path(workspace,".wbo");runtime.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="extract-",dir=runtime) as temp:
        staging=Path(temp);staged_raw=staging/"raw";staged_raw.mkdir()
        if suffix in {".md",".txt"}:
            shutil.copy2(material,staged_raw/"source.md")
        else:
            # The upstream extractor receives a staged copy, never the original or live vault.
            input_dir=staging/"input";input_dir.mkdir()
            source=input_dir/Path(display_name).name
            shutil.copy2(material,source)
            cmd=[sys.executable,str(script_path("extract")),str(source),"--vault",str(staging),"--force"]
            if max_rows is not None:cmd.extend(["--max-rows",str(max_rows)])
            result=subprocess.run(cmd,capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=timeout,check=False,env={**os.environ,"PYTHONUTF8":"1"})
            if result.returncode!=0:
                raise RuntimeError(f"Knowledge Compiler extraction failed (exit {result.returncode}): {result.stderr[-2000:] or result.stdout[-2000:]}")
        extracted=[]
        for path in sorted(staged_raw.rglob("*")):
            if path.is_symlink():raise ValueError("Extractor produced a symbolic link")
            if path.is_file() and not path.name.startswith("."):extracted.append(path.relative_to(staged_raw))
        primary=next((p for p in extracted if p.suffix.lower()==".md"),None)
        if primary is None:raise RuntimeError("Extractor produced no Markdown file")
        _check_archive_paths(workspace, (target / relative for relative in extracted))
        hashes = {
            (target / relative).relative_to(workspace).as_posix(): sha256_file(staged_raw / relative)
            for relative in extracted
        }
        primary_text = (staged_raw / primary).read_text(encoding="utf-8", errors="replace")
        if target.exists():raise FileExistsError("Extraction snapshot already exists")
        staged_raw.rename(target)
    primary_path=target/primary
    return {"extractor":extractor,"extraction_id":extraction_id,"options":options,
            "raw_path":primary_path.relative_to(workspace).as_posix(),"raw_sha256":hashes,"extracted_at":_now(),
            "stats":{"duration_ms":int((time.monotonic()-started)*1000),"file_count":len(extracted),
                     "primary_chars":len(primary_text),"empty_warning":not bool(primary_text.strip())}}

def ingest_source(workspace,source,force=False,max_rows=None,historical=False,timeout=300,version_of=None):
    workspace=Path(workspace).resolve();original=_original_path(workspace,source);suffix=original.suffix.lower()
    if suffix not in SUPPORTED:
        raise ValueError(f"Unsupported source extension: {suffix}. Supported: {', '.join(sorted(SUPPORTED))}")
    if max_rows is not None and max_rows<1:raise ValueError("--max-rows must be positive")
    if timeout<1:raise ValueError("--timeout must be positive")
    digest=sha256_file(original)
    with file_lock(registry_path(workspace),timeout=timeout+30):
        registry=load_registry(workspace)
        source_id,identity,display_name,archived=identify(workspace,original,registry,version_of)
        record=find_source(registry,source_id)
        if record and record["identity_sha256"]!=identity:raise ValueError("Source identity collision")
        if archived and archived["sha256"]!=digest:raise ValueError("Registered original was modified")
        if record is None:
            record={"source_id":source_id,"identity_sha256":identity,"display_name":display_name,"latest_version":digest,"versions":[]}
            registry["sources"].append(record)
        version=find_version(record,digest)
        if version:
            try:
                archived_paths = (version["original_path"], *version.get("raw_sha256", {}))
                _check_archive_paths(workspace, (safe_path(workspace, path) for path in archived_paths))
                errors=verify_version(workspace,version)
                if errors:raise ValueError("; ".join(errors))
            except Exception as exc:
                try:_record(workspace,{"at":_now(),"status":"failed","stage":"validation","source_id":source_id,
                                       "source_sha256":digest,"error":str(exc)[:1000]})
                except Exception:pass
                raise
        stage = "archive"
        expected_options = {"max_rows": max_rows}
        try:
            material = (
                safe_path(workspace, version["original_path"]) if version
                else _store_original(workspace, original, source_id, digest, suffix)
            )
            material_suffix = material.suffix.lower()
            expected_extractor = _extractor_id(material_suffix)
            matching = next(
                (item for item in reversed((version or {}).get("extractions", []))
                 if item.get("extractor") == expected_extractor and item.get("options") == expected_options),
                None,
            )
            if matching and not force:
                extraction, status = matching, "unchanged"
            else:
                stage = "extraction"
                extraction = _extract(workspace, material, material.name, source_id, digest, material_suffix, max_rows, timeout)
                status = "copied" if material_suffix in {".md", ".txt"} else "extracted"
        except Exception as exc:
            error = _archive_error(exc)
            failure = {
                "at": _now(), "status": "failed", "stage": stage, "source_id": source_id,
                "source_sha256": digest, "error": str(error)[:1000],
            }
            if stage == "extraction":
                failure.update(extractor=expected_extractor, options=expected_options)
            try:
                _record(workspace, failure)
            except Exception:
                pass
            if error is not exc:
                raise error from exc
            raise
        is_new=version is None
        if is_new:
            version={"sha256":digest,"original_path":material.relative_to(workspace).as_posix(),
                     "created_at":_now(),"raw_path":extraction["raw_path"],"raw_paths":[],"raw_sha256":{},"extractions":[],"observed_paths":[]}
            record["versions"].append(version)
        if not matching or force:
            had_full_extraction=any(x.get("options")=={"max_rows":None} for x in version["extractions"])
            version["extractions"].append(extraction);version["raw_sha256"].update(extraction["raw_sha256"])
            version["raw_paths"]=sorted(version["raw_sha256"])
            # Prefer a full extraction; until one exists, point at the latest available sample.
            if max_rows is None or not had_full_extraction:
                version["raw_path"]=extraction["raw_path"]
        # Store workspace-relative paths only; external absolute paths may contain private data.
        try:observed=original.relative_to(workspace).as_posix()
        except ValueError:observed="external:"+original.name
        record.setdefault("observed_paths",[])
        if observed not in record["observed_paths"]:record["observed_paths"].append(observed)
        version.setdefault("observed_paths",[])
        if observed not in version["observed_paths"]:version["observed_paths"].append(observed)
        # Reimporting a registered old version never rewinds the latest pointer.
        if is_new and not historical:record["latest_version"]=digest
        matches=possible_source_matches(workspace,registry,source_id,digest,original)
        save_registry(workspace,registry)
    manifest=scan_sources(workspace,max(100,math.ceil(material.stat().st_size/(1024*1024))))
    receipt={"status":status,"source_id":source_id,"source_sha256":digest,"material_path":version["original_path"],
             "raw_paths":list(extraction["raw_sha256"]),"latest_version":record["latest_version"],
             "historical_import":historical,"version_of":version_of,"possible_matches":matches,"manifest_summary":manifest["summary"],"extraction_id":extraction["extraction_id"],"extraction_stats":extraction.get("stats")}
    _record(workspace,{"at":_now(),**receipt})
    return receipt

def ingest_pending(workspace,force=False,max_rows=None,historical=False,timeout=300):
    inbox=safe_path(workspace,"inbox");results=[]
    for path in sorted(inbox.rglob("*")):
        if path.is_symlink() or not path.is_file() or path.suffix.lower() not in SUPPORTED:continue
        if any(part.startswith(".") for part in path.relative_to(inbox).parts):continue
        receipt=ingest_source(workspace,path,force,max_rows,historical,timeout)
        archived=safe_path(workspace,receipt["material_path"])
        if path.is_file() and sha256_file(path)==receipt["source_sha256"] and sha256_file(archived)==receipt["source_sha256"]:
            path.unlink()
            receipt["inbox_removed"]=True
            _record(workspace,{"at":_now(),"event":"inbox_cleared","source_id":receipt["source_id"],"source_sha256":receipt["source_sha256"],"path":path.relative_to(workspace).as_posix()})
        else:
            receipt["inbox_removed"]=False
            receipt["inbox_warning"]="Inbox file changed or disappeared during ingestion; it was not removed."
        results.append(receipt)
    manifest=scan_sources(workspace)
    for receipt in results:receipt["manifest_summary"]=manifest["summary"]
    return results
