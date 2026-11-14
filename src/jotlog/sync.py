"""Keeping a diary in step with its remote, when it has one."""

from __future__ import annotations

import logging

from . import gitops
from .diary import Diary
from .errors import JotlogError

log = logging.getLogger("jotlog.sync")


def target(diary: Diary) -> tuple[str, str] | None:
    """(remote, branch) to sync with, or None if this diary doesn't sync."""

    cfg = diary.config

    if not cfg.sync:
        return None

    remotes = gitops.remotes(diary.path)

    if not remotes:
        return None

    if cfg.remote:
        if cfg.remote not in remotes:
            raise JotlogError(
                "diary {0!r} is set to sync with remote {1!r}, but this clone "
                "has no such remote (it has: {2})".format(
                    diary.name, cfg.remote, ", ".join(remotes)))
        remote = cfg.remote

    else:
        remote = "origin" if "origin" in remotes else remotes[0]

    return remote, cfg.branch or gitops.current_branch(diary.path)


def pull(diary: Diary, offline: bool = False) -> bool:
    if offline:
        return False

    tgt = target(diary)

    if tgt is None:
        log.debug("%s: no remote to pull from", diary.name)
        return False

    return gitops.pull(diary.path, *tgt)


def push(diary: Diary, offline: bool = False) -> bool:
    if offline:
        return False

    tgt = target(diary)

    if tgt is None:
        log.debug("%s: no remote to push to", diary.name)
        return False

    if not gitops.has_commits(diary.path):
        return False

    gitops.push(diary.path, *tgt)

    return True
