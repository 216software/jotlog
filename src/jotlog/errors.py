class JotlogError(Exception):
    """An expected, user-facing problem.

    The command line prints these as a one-line message without a traceback.
    """


class RemoteUnreachable(JotlogError):
    """The remote couldn't be contacted (network down, wrong address...).

    `jotlog new` fails if this stops its pull.  If it stops the push, that is
    only a warning: the entry is already saved and committed locally, and
    `jotlog sync` can publish it later.
    """


class SyncDeferred(JotlogError):
    """Syncing was put off on purpose, to protect work that isn't jotlog's.

    This happens only for a diary inside a bigger repository (a project's
    code, say), when pulling or pushing would also move that other work.
    Like RemoteUnreachable, it fails `jotlog new` when it stops the pull, and
    is only a warning when it stops the push.
    """
