"""Keeping a diary in step with its remote, when it has one.

A diary is usually its own git repository.  It can also be a folder inside a
bigger one, such as a project keeping a log next to its code.  Then the diary
shares the repository's history and remote, so syncing is careful never to
move anyone else's work:

* it pulls only when that is a fast-forward and there are no uncommitted
  changes to other files, so it never rebases or merges your code (with
  such changes, it only fetches, and holds back if there is something new);
* it pushes only when every unpushed commit is the diary's own, so it never
  publishes your code before you do, and only to a branch the remote already
  has.

When it holds back it raises SyncDeferred.  If that happens to a pull,
`jotlog new` stops before writing anything; if to a push, it warns, and the
entry is already saved and committed.
"""

from __future__ import annotations

import logging

from . import gitops
from .diary import Diary
from .errors import JotlogError, SyncDeferred

log = logging.getLogger("jotlog.sync")


def in_shared_repo(diary: Diary) -> bool:
    """Is this diary a folder inside a bigger repository?"""

    root = gitops.repo_root(diary.path)

    return root is not None and root != diary.path.resolve()


def target(diary: Diary) -> tuple[str, str] | None:
    """(remote, branch) to sync with, or None if this diary doesn't sync."""

    cfg = diary.config

    if not cfg.sync:
        return None

    if gitops.repo_root(diary.path) is None:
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

    if not in_shared_repo(diary):
        return gitops.pull(diary.path, *tgt)

    if not gitops.remote_has_branch(diary.path, *tgt):
        return False

    if gitops.has_local_changes_outside(diary.path):
        if not gitops.remote_has_new_commits(diary.path, *tgt):
            return False

        raise SyncDeferred(
            "didn't pull the new commits on {0}/{1}, because files outside the "
            "diary have uncommitted changes".format(*tgt))

    gitops.pull_fast_forward(diary.path, *tgt)

    return True


def push(diary: Diary, offline: bool = False) -> bool:
    if offline:
        return False

    tgt = target(diary)

    if tgt is None:
        log.debug("%s: no remote to push to", diary.name)
        return False

    if not gitops.has_commits(diary.path):
        return False

    remote, branch = tgt

    if in_shared_repo(diary):
        if not gitops.remote_has_branch(diary.path, remote, branch):
            raise SyncDeferred(
                "didn't push, because {0} has no branch {1!r} yet; the entry "
                "will go with the branch when you push it".format(remote, branch))

        if gitops.has_unpushed_commits_outside(diary.path, remote):
            raise SyncDeferred(
                "didn't push, because {0!r} has unpushed commits that change "
                "files outside the diary; the entry will go with them when you "
                "push them".format(branch))

    gitops.push(diary.path, remote, branch)

    return True
