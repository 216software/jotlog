"""Tiny helpers for writing the simple TOML files jotlog uses.

Reading uses the standard library's tomllib.  Writing is limited to
strings, booleans and integers, which is all the config files contain.
"""

from __future__ import annotations


def quote(text: str) -> str:
    """A TOML basic string.  JSON string escaping is valid TOML."""
    import json

    return json.dumps(text, ensure_ascii=False)


def boolean(value: bool) -> str:
    return "true" if value else "false"
