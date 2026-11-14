"""The current time, in one place so tests can pin it.

Set JOTLOG_NOW to an ISO timestamp (for example 2026-03-04T09:30:00) to
make jotlog behave as if that were the current local time.  This exists
for the test suite; normal use never needs it.
"""

from __future__ import annotations

import datetime
import os


def now() -> datetime.datetime:
    override = os.environ.get("JOTLOG_NOW")
    if override:
        return datetime.datetime.fromisoformat(override)
    return datetime.datetime.now()


def inserted_stamp() -> str:
    """UTC timestamp recorded in the front matter of new entries."""
    return now().astimezone(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
