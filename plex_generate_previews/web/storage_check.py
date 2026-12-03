"""Detect a database that will be lost when the container is recreated.

In Docker, anything not under a mounted volume lives in the container's
own writable layer and is thrown away on every ``docker compose pull &&
up -d``. If DB_PATH points there, the dashboard password, settings and
queue history silently reset on each update. This module spots that case
so the app can warn about it instead of failing silently.
"""
import os
import re
from typing import Iterable, Optional

from ..utils import is_docker_environment

MOUNTINFO_PATH = "/proc/self/mountinfo"

_OCTAL_ESCAPE = re.compile(r"\\([0-7]{3})")


def _unescape(field: str) -> str:
    # mountinfo escapes space, tab, newline and backslash as \ooo octal.
    return _OCTAL_ESCAPE.sub(lambda m: chr(int(m.group(1), 8)), field)


def parse_mount_points(lines: Iterable[str]) -> list:
    """Return the mount points listed in /proc/self/mountinfo lines."""
    points = []
    for line in lines:
        fields = line.split()
        if len(fields) > 4:
            points.append(_unescape(fields[4]))
    return points


def _covering_mount(path: str, mount_points: Iterable[str]) -> str:
    """The deepest mount point that contains ``path``."""
    best = "/"
    for mp in mount_points:
        mp = mp.rstrip("/") or "/"
        if mp == "/":
            continue
        if (path == mp or path.startswith(mp + "/")) and len(mp) > len(best):
            best = mp
    return best


def db_storage_warning(
    db_path: str,
    mountinfo_path: str = MOUNTINFO_PATH,
    in_container: Optional[bool] = None,
) -> Optional[str]:
    """Return a warning if ``db_path`` is not on a mounted volume, else None.

    Only applies inside a container: outside one, a database on the root
    filesystem is perfectly durable. Returns None when it can't tell
    (e.g. no /proc on macOS/Windows), so it never warns on a guess.
    """
    if in_container is None:
        in_container = is_docker_environment()
    if not in_container:
        return None

    try:
        with open(mountinfo_path, encoding="utf-8", errors="replace") as f:
            mount_points = parse_mount_points(f)
    except OSError:
        return None
    if not mount_points:
        return None

    db_dir = os.path.dirname(os.path.realpath(db_path))
    if _covering_mount(db_dir, mount_points) != "/":
        return None

    return (
        f"The database ({db_path}) is not on a mounted volume, so it is "
        "deleted whenever the container is recreated (for example on every "
        "image update). The dashboard password, settings and queue history "
        f"will reset. Mount a host folder at {db_dir}, or set DB_PATH to a "
        "file inside a folder that is already mounted."
    )
