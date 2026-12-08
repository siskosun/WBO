"""Recognize filesystem metadata that does not belong to WBO assets."""

from pathlib import Path


APPLEDOUBLE_MAGIC = b"\x00\x05\x16\x07"


def is_platform_metadata(path: Path) -> bool:
    name = path.name.casefold()
    if name != ".ds_store" and not name.startswith("._"):
        return False
    if path.is_symlink() or not path.is_file():
        return False
    if name == ".ds_store":
        return True
    with path.open("rb") as handle:
        return handle.read(len(APPLEDOUBLE_MAGIC)) == APPLEDOUBLE_MAGIC


def ignore_platform_metadata(directory, names):
    root = Path(directory)
    return {name for name in names if is_platform_metadata(root / name)}
