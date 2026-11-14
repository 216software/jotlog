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
