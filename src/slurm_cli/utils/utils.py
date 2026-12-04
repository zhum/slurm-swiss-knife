import json
import os
import tempfile
from typing import Any

from rich.console import Console
from rich.theme import Theme

theme = Theme(
    {
        "info": "dim cyan",
        "warning": "dim yellow",
        "danger": "dim red",
        "success": "dim green",
        "object": "b cyan",
        "str": "bright_green",
        "label": "bright_blue",
        "partition": "b cyan",
        "nodes": "b yellow",
        "time": "b green",
        "qos": "b red",
        "allow": "b green",
        "deny": "b red",
    }
)
console = Console(theme=theme)


def cache_dir() -> str:
    """Per-user cache directory (with trailing slash): $TMPDIR/slurm_cli-UID, mode 0700.

    Caches hold data of every user (all jobs), so they must not be shared in /tmp.
    A directory somebody else created (or a symlink) is never used; a private
    temporary one is used instead (the cache then lasts for this run only).
    """
    path = os.path.join(tempfile.gettempdir(), f"slurm_cli-{os.getuid()}")
    try:
        os.makedirs(path, mode=0o700, exist_ok=True)
        st = os.lstat(path)
        if st.st_uid != os.getuid() or not os.path.isdir(path) or os.path.islink(path):
            raise PermissionError(path)
        os.chmod(path, 0o700)
    except OSError:
        path = tempfile.mkdtemp(prefix="slurm_cli-")
    return path + "/"


def write_json_atomic(path: str, data: Any) -> None:
    """Write JSON (mode 0600) so readers never see a half-written file."""
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or ".", prefix=".tmp-")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise
