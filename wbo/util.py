import hashlib,json,os,tempfile,time
from contextlib import contextmanager
from pathlib import Path

def sha256_file(p):
    digest=hashlib.sha256()
    with p.open("rb") as handle:
        for chunk in iter(lambda:handle.read(1048576),b""):
            digest.update(chunk)
    return digest.hexdigest()

def atomic_write_text(path,content):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    if path.is_symlink() or path.parent.is_symlink():raise ValueError(f"Unsafe write path: {path}")
    fd,name=tempfile.mkstemp(prefix=".wbo-",suffix=".tmp",dir=path.parent)
    try:
        with os.fdopen(fd,"w",encoding="utf-8",newline="\n") as handle:
            handle.write(content);handle.flush();os.fsync(handle.fileno())
        os.replace(name,path)
    finally:
        if os.path.exists(name):os.unlink(name)

def write_json(path,value):
    import json
    atomic_write_text(path,json.dumps(value,ensure_ascii=False,indent=2)+"\n")

def safe_path(root,value):
    root=Path(root).absolute()
    raw=Path(value)
    candidate=raw if raw.is_absolute() else root/raw
    if root.is_symlink() or ".." in candidate.parts or not candidate.is_relative_to(root):
        raise ValueError(f"Path escapes allowed directory: {value}")
    current=root
    for part in candidate.relative_to(root).parts:
        current=current/part
        if current.is_symlink():raise ValueError(f"Symbolic link is not allowed: {current}")
    if not candidate.resolve().is_relative_to(root.resolve()):
        raise ValueError(f"Path escapes allowed directory: {value}")
    return candidate

@contextmanager
def file_lock(key,timeout=30):
    path=Path(str(key)+".lock");path.parent.mkdir(parents=True,exist_ok=True)
    if path.is_symlink():raise ValueError("Unsafe lock path")
    with path.open("a+b") as f:
        start=time.monotonic()
        if os.name=="nt":
            import msvcrt
            if f.seek(0,os.SEEK_END)==0:f.write(b"\0");f.flush()
            while True:
                try:f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1);break
                except OSError:
                    if time.monotonic()-start>timeout:raise TimeoutError(str(path))
                    time.sleep(.05)
            try:yield
            finally:f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
        else:
            import fcntl
            while True:
                try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);break
                except BlockingIOError:
                    if time.monotonic()-start>timeout:raise TimeoutError(str(path))
                    time.sleep(.05)
            try:yield
            finally:fcntl.flock(f,fcntl.LOCK_UN)
