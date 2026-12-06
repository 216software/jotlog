"""The per-machine registry of diaries.

Lives at ~/.config/jotlog/config.toml (or $XDG_CONFIG_HOME/jotlog, or
$JOTLOG_CONFIG_DIR).  It records only each diary's name and where its
local copy lives, plus which one is the default.  Everything else
(remote address, sync state, layout) is asked of the diary itself, so it
can't drift out of date.  It is never synced: every machine keeps its
clones in different places.
"""

from __future__ import annotations

import os
import re
import tempfile
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .errors import JotlogError
from .tomlutil import quote

NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def config_dir() -> Path:
    override = os.environ.get("JOTLOG_CONFIG_DIR")

    if override:
        return Path(override)

    base = os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config")

    return Path(base) / "jotlog"


def config_path() -> Path:
    return config_dir() / "config.toml"


def validate_name(name: str) -> str:
    if not NAME_RE.match(name or ""):
        raise JotlogError(
            "invalid diary name {0!r}: use letters, digits, '-' and '_' "
            "(at most 64 characters)".format(name))
    return name


def slugify_name(text: str) -> str:
    slug = re.sub(r"[^a-z0-9_-]+", "-", text.lower()).strip("-")[:64].strip("-")
    return slug or "diary"


@dataclass
class Registry:
    diaries: dict = field(default_factory=dict)  # name -> Path
    default: str | None = None


def load_registry() -> Registry:
    path = config_path()

    if not path.exists():
        return Registry()

    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))

    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise JotlogError("can't read {0}: {1}".format(path, exc))

    diaries = {
        name: Path(value).expanduser()
        for name, value in (data.get("diaries") or {}).items()
        if isinstance(value, str)
    }

    default = data.get("default")

    return Registry(diaries, default if default in diaries else None)


def save_registry(reg: Registry) -> None:
    lines = []

    if reg.default:
        lines.append("default = {0}".format(quote(reg.default)))
        lines.append("")

    lines.append("[diaries]")

    for name in sorted(reg.diaries):
        lines.append("{0} = {1}".format(name, quote(str(reg.diaries[name]))))

    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)

    # Write to a temporary file and rename, so a crash can't leave a
    # half-written registry behind.
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".config-", suffix=".tmp")

    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        os.replace(tmp, path)

    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


# A diary's folder is named NAME-jotlog, so in a project it is plain which
# folder is jotlog's.  Listings drop the suffix again, and commands accept a
# name with or without it.
SUFFIX = "-jotlog"


def folder_name(name: str) -> str:
    """The folder `jotlog init NAME` creates: NAME-jotlog, unless NAME already
    mentions jotlog."""

    return name if "jotlog" in name.casefold() else name + SUFFIX


def short_name(name: str) -> str:
    """name without a trailing -jotlog, for listings."""

    if name.endswith(SUFFIX) and len(name) > len(SUFFIX):
        return name[:-len(SUFFIX)]

    return name


def lookup(reg: "Registry", name: str) -> str | None:
    """The registered name meant by name: itself, or name-jotlog."""

    for candidate in (name, name + SUFFIX):
        if candidate in reg.diaries:
            return candidate

    return None


def register(name: str, path, make_default: bool = False) -> None:
    validate_name(name)
    path = Path(path).resolve()

    reg = load_registry()

    if name in reg.diaries:
        raise JotlogError("a diary named {0!r} is already registered at {1}".format(
            name, reg.diaries[name]))

    for other, other_path in reg.diaries.items():
        if other_path.resolve() == path:
            raise JotlogError("{0} is already registered as {1!r}".format(path, other))

    reg.diaries[name] = path

    if make_default or reg.default is None:
        reg.default = name

    save_registry(reg)


def unregister(name: str) -> Path:
    reg = load_registry()
    found = lookup(reg, name)

    if found is None:
        raise JotlogError("no diary named {0!r}.  {1}".format(name, known_hint(reg)))

    name = found

    path = reg.diaries.pop(name)

    if reg.default == name:
        reg.default = next(iter(reg.diaries)) if len(reg.diaries) == 1 else None

    save_registry(reg)

    return path


def set_default(name: str) -> None:
    reg = load_registry()
    found = lookup(reg, name)

    if found is None:
        raise JotlogError("no diary named {0!r}.  {1}".format(name, known_hint(reg)))

    name = found

    reg.default = name
    save_registry(reg)


def known_hint(reg: Registry) -> str:
    if not reg.diaries:
        return "No diaries are registered yet."

    return "Known diaries: {0}.".format(", ".join(sorted(reg.diaries)))


def resolve_diary(requested: str | None = None, cwd=None) -> tuple[str, Path]:
    """Decide which diary a command applies to.

    In order: the -d/--diary option, $JOTLOG_DIARY, the diary whose
    folder you are inside (or that a .jotlog.toml at or above you points
    to), the default diary, the only diary there is.
    """

    from .diary import find_diary_root

    reg = load_registry()

    requested = requested or os.environ.get("JOTLOG_DIARY")

    if requested:
        found = lookup(reg, requested)

        if found is not None:
            return found, reg.diaries[found]

        raise JotlogError("no diary named {0!r}.  {1}".format(
            requested, known_hint(reg)))

    root = find_diary_root(cwd or Path.cwd())

    if root:
        for name, path in reg.diaries.items():
            if path.resolve() == root:
                return name, path

        return root.name, root

    if reg.default:
        return reg.default, reg.diaries[reg.default]

    if len(reg.diaries) == 1:
        name = next(iter(reg.diaries))
        return name, reg.diaries[name]

    if not reg.diaries:
        raise JotlogError(
            "no diaries yet.  Create one with `jotlog init NAME`, or "
            "register an existing one with `jotlog add PATH`.")

    raise JotlogError(
        "several diaries and none selected.  Use -d NAME, set JOTLOG_DIARY, "
        "run from inside a diary, or pick a default with `jotlog default NAME`.  "
        + known_hint(reg))
