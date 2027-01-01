"""Record 67: in-app update awareness for ZiMiL.

The owner asked: when an update lands on GitHub, the app itself should
say so — one tap updates. Two distinct stale states matter on a Termux
device whose checkout can switch branches (`git checkout main`) while
the old server process keeps running:

1. ``update_available`` — the checkout's HEAD sha differs from the
   remote branch sha (new commits on GitHub, not pulled yet).
2. ``restart_needed`` — the files on disk carry a newer APP_VERSION
   than the version this server *process* was started with (branch
   switched / files pulled, but the old process still serves them).

Both are fixed by the same owner action: ``scripts/dooz.sh update``
(ff-pull current branch + restart server), spawned detached from
``POST /api/hq/update`` by the web UI itself.
"""
from __future__ import annotations

import re
import subprocess
import time
from pathlib import Path

_CACHE_TTL = 240.0  # ls-remote is a network call; cache it (force bypasses)
_cache: dict = {"at": 0.0, "payload": None}
_LOCK_STALE_S = 180.0


def disk_version(base_dir: Path) -> str | None:
    """APP_VERSION read straight from the config *file* (no import —
    a long-running stale process must still see the new files)."""
    try:
        text = (Path(base_dir) / "zimil" / "core" / "config.py").read_text(encoding="utf-8")
    except Exception:
        return None
    m = re.search(r'^\s*APP_VERSION\s*=\s*"([^"]+)"', text, re.M)
    return m.group(1) if m else None


def process_version() -> str | None:
    try:
        from zimil.core import config

        return str(config.APP_VERSION)
    except Exception:
        return None


def _git(base_dir: Path, *args: str, timeout: float = 8.0) -> str | None:
    try:
        out = subprocess.run(
            ["git", "-C", str(base_dir), *args],
            capture_output=True, text=True, timeout=timeout,
        )
    except Exception:
        return None
    if out.returncode != 0:
        return None
    return (out.stdout or "").strip() or None


def git_current(base_dir: Path) -> tuple[str | None, str | None]:
    """(branch, sha) of the checkout, or (None, None) outside a repo."""
    branch = _git(base_dir, "rev-parse", "--abbrev-ref", "HEAD", timeout=5.0)
    if branch == "HEAD":  # detached
        branch = None
    sha = _git(base_dir, "rev-parse", "HEAD", timeout=5.0)
    return branch, sha


def remote_sha(base_dir: Path, branch: str | None) -> str | None:
    if not branch:
        return None
    line = _git(base_dir, "ls-remote", "origin", branch, timeout=8.0)
    if not line:
        return None
    sha = line.split()[0].strip()
    return sha or None


def compare_status(local_sha: str | None, remote: str | None,
                   proc_ver: str | None, disk_ver: str | None) -> dict:
    """Pure decision logic (unit-testable without git/network)."""
    update_available = bool(local_sha and remote and local_sha != remote)
    restart_needed = bool(proc_ver and disk_ver and proc_ver != disk_ver)
    return {
        "update_available": update_available,
        "restart_needed": restart_needed,
    }


def build_status(base_dir: Path, force: bool = False) -> dict:
    now = time.time()
    if not force and _cache["payload"] is not None and now - _cache["at"] < _CACHE_TTL:
        return dict(_cache["payload"])
    base = Path(base_dir)
    branch, local_sha = git_current(base)
    remote = remote_sha(base, branch)
    proc_ver = process_version()
    disk_ver = disk_version(base)
    decision = compare_status(local_sha, remote, proc_ver, disk_ver)
    payload = {
        "ok": True,
        "branch": branch,
        "local_sha": (local_sha or "")[:7],
        "remote_sha": (remote or "")[:7],
        "remote_reachable": bool(remote),
        "files_version": disk_ver,
        "process_version": proc_ver,
        **decision,
        "checked_at": now,
    }
    _cache.update(at=now, payload=payload)
    return dict(payload)


def _lock_path(base_dir: Path) -> Path:
    return Path(base_dir) / "data" / ".ui_update.lock"


def update_in_progress(base_dir: Path) -> bool:
    lock = _lock_path(base_dir)
    try:
        return lock.exists() and (time.time() - lock.stat().st_mtime) < _LOCK_STALE_S
    except Exception:
        return False


def start_update(base_dir: Path) -> dict:
    """Spawn `dooz.sh update` detached (it ff-pulls the current branch,
    stops this server and starts a fresh one). The lockfile stops a
    double-tap from launching two updates at once."""
    base = Path(base_dir)
    if update_in_progress(base):
        return {"ok": False, "error": "في تحديث شغال أصلًا — استنى لحظة."}
    try:
        (base / "data").mkdir(parents=True, exist_ok=True)
        lock = _lock_path(base)
        lock.write_text(str(time.time()), encoding="utf-8")
        log_path = base / "data" / "ui_update.log"
        log_path.touch(mode=0o600, exist_ok=True)
        log_path.chmod(0o600)
        # Popen duplicates stdout/stderr into the child. Close the parent's
        # descriptor immediately so repeated update checks do not leak FDs.
        with log_path.open("ab") as log:
            proc = subprocess.Popen(
                ["bash", "scripts/dooz.sh", "update"],
                cwd=str(base), stdin=subprocess.DEVNULL,
                stdout=log, stderr=log, start_new_session=True,
            )
        return {"ok": True, "started": True, "pid": proc.pid}
    except Exception as exc:  # pragma: no cover - exercised via mock in tests
        try:
            _lock_path(base).unlink(missing_ok=True)
        except OSError:
            pass
        return {"ok": False, "error": f"تعذر بدء التحديث: {type(exc).__name__}: {str(exc)[:140]}"}
