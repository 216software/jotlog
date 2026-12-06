class JotlogError(Exception):
    """An expected, user-facing problem.

    The command line prints these as a one-line message without a traceback.
    """


class RemoteUnreachable(JotlogError):
    """The remote couldn't be contacted (network down, wrong address...).

    Writing commands treat this as a warning, not a failure: the entry is
    still saved and committed locally, and `jotlog sync` can publish it
    later.
    """


class SyncDeferred(JotlogError):
    """Syncing was put off on purpose, to protect work that isn't jotlog's.

    This happens only for a diary inside a bigger repository (a project's
    code, say), when pulling or pushing would also move that other work.
    Like RemoteUnreachable, writing commands warn and carry on.
    """
