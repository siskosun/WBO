from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

from .util import atomic_write_text,file_lock,safe_path,sha256_file

SCRIPTS={"query":"vault_query.py","lint":"vault_lint.py","correct":"vault_correct.py","extract":"extract_source.py"}

def script_path(command):
    if command not in SCRIPTS:raise ValueError(f"Unsupported Knowledge Compiler command: {command}")
    path=Path(__file__).resolve().parents[1]/"vendor"/"knowledge-compiler"/"scripts"/SCRIPTS[command]
    if not path.is_file():raise FileNotFoundError("Knowledge Compiler submodule missing; run git submodule update --init --recursive")
    return path

def run(command,args):
    return subprocess.call([sys.executable,str(script_path(command)),*args],env={**os.environ,"PYTHONUTF8":"1"})

def _protected(relative):
    p=Path(relative)
    return p.parts[0]=="sources" or p.name=="index.md"

def _copy_wiki(workspace,vault):
    wiki=safe_path(workspace,"wiki")
    staged=vault/"wiki";staged.mkdir()
    baseline={}
    for path in sorted(wiki.rglob("*.md")):
        if not path.is_file() or path.is_symlink():continue
        safe_path(workspace,path)
        relative=path.relative_to(wiki)
        destination=staged/relative;destination.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(path,destination)
        baseline[relative.as_posix()]=sha256_file(path)
    for name in ("index.md","log.md","purpose.md","AGENTS.md"):
        path=safe_path(workspace,name)
        if path.is_file():shutil.copy2(path,vault/name)
    return baseline

def correct_workspace(workspace,fact,stale=None,target=None,replacement=None,apply=False,timeout=300):
    """Run upstream correction against a disposable knowledge-only vault.

    Write back only changed, preexisting, non-protected wiki Markdown files.
    The original source archive, extraction archive, workflows and other assets
    are never passed to the upstream correction process.
    """
    workspace=Path(workspace).resolve()
    if apply and not stale:raise ValueError("--apply requires an explicit --stale claim")
    if timeout<1:raise ValueError("--timeout must be positive")
    if target:
        candidate=Path(target)
        if candidate.is_absolute() or ".." in candidate.parts or "\\" in target:
            raise ValueError("Correction target must be a wiki note title or workspace-relative wiki path")
        if "/" in target:
            path=safe_path(workspace,target)
            wiki=safe_path(workspace,"wiki")
            if not path.is_relative_to(wiki) or _protected(path.relative_to(wiki)):
                raise ValueError("Correction target must be a non-protected note inside wiki/")
    runtime=safe_path(workspace,".wbo");runtime.mkdir(parents=True,exist_ok=True)
    with file_lock(runtime/"knowledge-write",timeout=timeout+30):
        with tempfile.TemporaryDirectory(prefix="correct-",dir=runtime) as temp:
            vault=Path(temp)
            baseline=_copy_wiki(workspace,vault)
            args=[fact,"--vault-path",str(vault),"--json"]
            if stale:args.extend(["--stale",stale])
            if target:args.extend(["--target",target])
            if replacement:args.extend(["--replacement",replacement])
            if apply:args.append("--apply")
            completed=subprocess.run([sys.executable,str(script_path("correct")),*args],
                                     capture_output=True,text=True,encoding="utf-8",errors="replace",
                                     timeout=timeout,check=False,env={**os.environ,"PYTHONUTF8":"1"})
            try:payload=json.loads(completed.stdout)
            except json.JSONDecodeError:
                raise RuntimeError(f"Correction returned invalid JSON: {completed.stderr[-1500:] or completed.stdout[-1500:]}")
            if not isinstance(payload,dict):raise RuntimeError("Correction returned an unexpected JSON result")
            changed=[];blocked=[]
            if apply and completed.returncode==0 and payload.get("applied"):
                staged=vault/"wiki"
                for relative,before in baseline.items():
                    copy=safe_path(staged,relative)
                    if not copy.is_file():
                        blocked.append("deleted wiki/"+relative);continue
                    if sha256_file(copy)==before:continue
                    if _protected(relative):
                        blocked.append("protected wiki/"+relative);continue
                    original=safe_path(workspace,"wiki/"+relative)
                    if not original.is_file() or sha256_file(original)!=before:
                        raise RuntimeError(f"Correction aborted: note changed concurrently: {relative}")
                    changed.append((relative,original,copy.read_text(encoding="utf-8"),before))
                for copy in staged.rglob("*.md"):
                    relative=copy.relative_to(staged).as_posix()
                    if relative not in baseline:blocked.append("new wiki/"+relative)
                if blocked:
                    raise RuntimeError("Correction proposed unsupported changes; no changes applied: "+", ".join(blocked))
                if changed:
                    backup=safe_path(workspace,f".wbo/backups/corrections/{uuid.uuid4().hex}")
                    written=[]
                    try:
                        for relative,original,content,before in changed:
                            if sha256_file(original)!=before:raise RuntimeError(f"Note changed concurrently: {relative}")
                            saved=backup/relative;saved.parent.mkdir(parents=True,exist_ok=True)
                            shutil.copy2(original,saved)
                            if sha256_file(saved)!=before:raise RuntimeError(f"Backup verification failed: {relative}")
                            atomic_write_text(original,content)
                            written.append((original,saved))
                    except Exception:
                        for original,saved in reversed(written):shutil.copy2(saved,original)
                        raise
                    payload["wbo_backup_path"]=backup.relative_to(workspace).as_posix()
            payload["wbo_write_scope"]="existing wiki notes only; excludes sources/ and indexes"
            payload["wbo_applied_files"]=["wiki/"+relative for relative,_,_,_ in changed]
            if apply and not changed:payload["applied"]=False
            return completed.returncode,payload
