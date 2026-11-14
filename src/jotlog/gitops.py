"""Everything jotlog asks of the storage layer, implemented with git.

Git is an implementation detail.  The rest of jotlog only calls the
functions in this module, so another way of storing and syncing diaries
could replace it.
"""

from __future__ import annotations

import logging
import re
import subprocess
from pathlib import Path

from .errors import JotlogError, RemoteUnreachable

log = logging.getLogger("jotlog.git")


def run(path, *args, check=True) -> subprocess.CompletedProcess:
    """Run git in path, capturing output."""

    log.debug("git %s  (in %s)", " ".join(args), path)

    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=path,
            capture_output=True,
            text=True,
        )

    except FileNotFoundError:
        raise JotlogError("git is not installed (or not on your PATH)")

    if check and proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        raise JotlogError("git {0} failed: {1}".format(args[0], detail))

    return proc


def init(path) -> None:
    run(path, "init", "-q", "-b", "main")


def clone(url: str, dest) -> None:
    dest = Path(dest)
    run(dest.parent if dest.parent.is_dir() else Path.cwd(),
        "clone", "-q", url, str(dest))


def remotes(path) -> list[str]:
    out = run(path, "remote").stdout.split()
    return out


def remote_url(path, remote: str) -> str:
    return run(path, "remote", "get-url", remote).stdout.strip()


def add_remote(path, name: str, url: str) -> None:
    run(path, "remote", "add", name, url)


def current_branch(path) -> str:
    proc = run(path, "symbolic-ref", "--short", "-q", "HEAD", check=False)
    return proc.stdout.strip() or "main"


def user_name(path) -> str:
    return run(path, "config", "user.name", check=False).stdout.strip()


def has_commits(path) -> bool:
    return run(path, "rev-parse", "--verify", "-q", "HEAD", check=False).returncode == 0


def commit_paths(path, paths, message: str) -> bool:
    """Commit just these paths.  Returns False if nothing had changed."""

    paths = [str(p) for p in paths]

    run(path, "add", "--", *paths)

    unchanged = run(
        path, "diff", "--cached", "--quiet", "--", *paths,
        check=False).returncode == 0

    if unchanged and has_commits(path):
        return False

    if has_commits(path):
        run(path, "commit", "-q", "-m", message, "--", *paths)

    else:
        run(path, "commit", "-q", "-m", message)

    return True


def remote_has_branch(path, remote: str, branch: str) -> bool:
    proc = run(path, "ls-remote", "--exit-code", "--heads", remote, branch,
               check=False)

    if proc.returncode == 0:
        return True

    if proc.returncode == 2:
        return False

    raise RemoteUnreachable("can't reach remote {0!r}: {1}".format(
        remote, (proc.stderr or proc.stdout).strip()))


def pull(path, remote: str, branch: str) -> bool:
    """Bring in remote changes.  Returns False if the remote has nothing yet."""

    if not remote_has_branch(path, remote, branch):
        return False

    proc = run(path, "pull", "--rebase", "--autostash", "-q", remote, branch,
               check=False)

    if proc.returncode != 0:
        raise JotlogError(
            "pulling from {0} failed: {1}\n"
            "If a rebase is in progress, run `git rebase --abort` in {2} "
            "to get back to where you were.".format(
                remote, (proc.stderr or proc.stdout).strip(), path))

    return True


def push(path, remote: str, branch: str) -> None:
    proc = run(path, "push", "-q", "-u", remote, branch, check=False)

    if proc.returncode != 0:
        raise RemoteUnreachable("couldn't push to {0}: {1}".format(
            remote, (proc.stderr or proc.stdout).strip()))


def fetch(path) -> None:
    run(path, "fetch", "-q", check=False)


def status(path) -> dict:
    """Local view of a diary's state.  Never touches the network."""

    dirty = bool(run(path, "status", "--porcelain", check=False).stdout.strip())

    counts = run(path, "rev-list", "--left-right", "--count", "HEAD...@{upstream}",
                 check=False)

    ahead = behind = None

    if counts.returncode == 0:
        left, right = counts.stdout.split()
        ahead, behind = int(left), int(right)

    return {"dirty": dirty, "ahead": ahead, "behind": behind}


def display_url(url: str) -> str:
    """A remote URL that's safe to print: no embedded credentials."""

    return re.sub(r"(://)[^/@]*@", r"\1", url)
