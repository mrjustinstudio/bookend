"""Start Bookend in its container as PUID:PGID, the way the *arr images do.

- ``PUID`` / ``PGID``: the user and group that own the data folder (default 1000:1000).
  ``PUID=0`` keeps running as root, like the images before 0.9.
- ``UMASK`` (default 022): the permissions of new files.
- Started with ``docker run --user``, there's nothing to switch.

Images before 0.9 ran as root, so an existing data folder belongs to root. It's
handed to PUID:PGID once, only when something in it isn't theirs.

The Dockerfile runs ``python -m bookend.container bookend``; this needs nothing
the Python image doesn't already have.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def _number(name: str, default: str) -> int:
    raw = os.environ.get(name, "").strip() or default
    try:
        value = int(raw)
    except ValueError:
        raise SystemExit(f"bookend: {name} must be a number, not {raw!r}") from None
    if value < 0:
        raise SystemExit(f"bookend: {name} can't be below 0")
    return value


def _umask() -> int:
    raw = os.environ.get("UMASK", "").strip() or "022"
    try:
        value = int(raw, 8)
    except ValueError:
        raise SystemExit(f"bookend: UMASK must be three octal digits such as 022, not {raw!r}") from None
    if not 0 <= value <= 0o777:
        raise SystemExit(f"bookend: UMASK must be three octal digits such as 022, not {raw!r}")
    return value


def _owner(path: str) -> tuple[int, int]:
    st = os.lstat(path)
    return st.st_uid, st.st_gid


def _everything_in(folder: Path):
    for root, dirs, files in os.walk(folder):
        yield root
        for name in dirs + files:
            yield os.path.join(root, name)


def _not_theirs(folder: Path, uid: int, gid: int) -> bool:
    return any(_owner(p) != (uid, gid) for p in _everything_in(folder))


def _give(folder: Path, uid: int, gid: int) -> None:
    for p in _everything_in(folder):
        os.lchown(p, uid, gid)


def main(argv: list[str] | None = None) -> None:
    command = list(sys.argv[1:] if argv is None else argv) or ["bookend"]
    os.umask(_umask())
    if os.geteuid() != 0:
        os.execvp(command[0], command)  # noqa: S606 (the container's own command, no shell)
        return
    uid = _number("PUID", "1000")
    gid = _number("PGID", "1000")
    if uid == 0:
        os.execvp(command[0], command)  # noqa: S606 (the container's own command, no shell)
        return
    data = Path(os.environ.get("BOOKEND_DATA_DIR") or "/data")
    data.mkdir(parents=True, exist_ok=True)
    if _not_theirs(data, uid, gid):
        sys.stderr.write(f"bookend: giving {data} to {uid}:{gid}\n")
        _give(data, uid, gid)
    os.environ["HOME"] = str(data)
    # Groups first: once the user changes, the group can't.
    os.setgroups([])
    os.setgid(gid)
    os.setuid(uid)
    # Reviewed: the container's own command (the Dockerfile's CMD, or one given to docker run
    # by whoever runs the container), run without a shell. Nothing from the website reaches it.
    # nosemgrep: python.lang.security.audit.dangerous-os-exec-tainted-env-args.dangerous-os-exec-tainted-env-args
    os.execvp(command[0], command)  # noqa: S606 (the container's own command, no shell)


if __name__ == "__main__":
    main()
