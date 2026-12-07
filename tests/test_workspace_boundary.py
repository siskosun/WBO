import pytest
from wbo.workspace import init_workspace

def test_init_rejects_linked_workspace_directory(tmp_path):
    outside=tmp_path/"outside";outside.mkdir()
    root=tmp_path/"workspace";root.mkdir()
    try:
        (root/"wiki").symlink_to(outside,target_is_directory=True)
    except OSError:
        pytest.skip("Symbolic links unavailable on this platform")
    with pytest.raises(ValueError,match="Symbolic link"):
        init_workspace(root)
    assert not list(outside.iterdir())
