"""A diary: a folder of entry files plus a small settings file.

The settings live inside the diary, in .jotlog/config.toml, so they
travel with it to every machine that clones it.

Two layouts:

journal   One file per day (per author, if per_author is on), edited
          over the day:  entries/2026/03/2026-03-04.md

log       One file per record, never edited by anyone else, so people
          can add records at the same time without conflicts:
          records/2026/03/2026-03-04T0930-fixed-the-gate.md
"""

from __future__ import annotations

import datetime
import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

from . import entries, gitops
from .errors import JotlogError
from .tomlutil import boolean, quote

CONFIG_DIR = ".jotlog"
CONFIG_FILE = "config.toml"
POINTER_FILE = ".jotlog.toml"
FORMAT_VERSION = 1

LAYOUTS = {"journal": "entries", "log": "records"}


def config_file(path) -> Path:
    return Path(path) / CONFIG_DIR / CONFIG_FILE


def pointer_file(folder) -> Path:
    """Where a project says which diary is its own: .jotlog.toml in its top folder.

    It holds one setting, the diary's folder relative to the file:

        diary = "log"

    It is committed with the project, so every clone finds the same diary
    from any folder in the project, registered or not.
    """

    return Path(folder) / POINTER_FILE


def read_pointer(folder) -> Path:
    """The diary a folder's .jotlog.toml points to.  Errors if it's no good."""

    pointer = pointer_file(folder)

    try:
        data = tomllib.loads(pointer.read_text(encoding="utf-8"))

    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise JotlogError("can't read {0}: {1}".format(pointer, exc))

    target = data.get("diary")

    if not isinstance(target, str) or not target.strip():
        raise JotlogError('{0} should say which folder is the diary, '
                          'like: diary = "log"'.format(pointer))

    if Path(target).is_absolute() or target.startswith("~"):
        raise JotlogError(
            "{0} points to {1!r}; use a path relative to the file, so it "
            "works on every machine".format(pointer, target))

    path = (Path(folder) / target).resolve()

    if not config_file(path).is_file():
        raise JotlogError(
            "{0} points to {1}, which isn't a diary (was it moved?)".format(
                pointer, path))

    return path


def write_pointer(folder, diary_path) -> Path:
    """Make folder's .jotlog.toml point to diary_path.  Returns the file."""

    pointer = pointer_file(folder)
    target = Path(os.path.relpath(Path(diary_path).resolve(), Path(folder).resolve()))

    pointer.write_text(
        "# Which folder holds this project's jotlog diary.  jotlog run anywhere\n"
        "# in the project uses it.\n"
        "diary = {0}\n".format(quote(target.as_posix())),
        encoding="utf-8")

    return pointer


def find_diary_root(start) -> Path | None:
    """The diary for start: the nearest folder at or above it that is a diary,
    or that has a .jotlog.toml pointing to one.  Nearest wins.
    """

    start = Path(start).resolve()

    for folder in [start, *start.parents]:
        if config_file(folder).is_file():
            return folder

        if pointer_file(folder).is_file():
            return read_pointer(folder)

    return None


@dataclass
class DiaryConfig:
    title: str
    layout: str = "journal"
    per_author: bool = False
    sync: bool = True
    remote: str | None = None
    branch: str | None = None
    format: int = FORMAT_VERSION

    def __post_init__(self):
        if self.layout not in LAYOUTS:
            raise JotlogError("unknown layout {0!r} (choose from: {1})".format(
                self.layout, ", ".join(LAYOUTS)))

    @classmethod
    def load(cls, path) -> "DiaryConfig":
        file = config_file(path)

        try:
            data = tomllib.loads(file.read_text(encoding="utf-8"))

        except FileNotFoundError:
            raise JotlogError(
                "{0} is not a jotlog diary (no {1}/{2}).  To adopt an "
                "existing folder of entries, run: jotlog add {0}".format(
                    path, CONFIG_DIR, CONFIG_FILE))

        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise JotlogError("can't read {0}: {1}".format(file, exc))

        if data.get("format", FORMAT_VERSION) > FORMAT_VERSION:
            raise JotlogError(
                "{0} uses a newer diary format than this jotlog understands; "
                "please upgrade jotlog".format(path))

        return cls(
            title=str(data.get("title") or Path(path).name),
            layout=str(data.get("layout", "journal")),
            per_author=bool(data.get("per_author", False)),
            sync=bool(data.get("sync", True)),
            remote=data.get("remote"),
            branch=data.get("branch"),
            format=int(data.get("format", FORMAT_VERSION)),
        )

    def save(self, path) -> Path:
        file = config_file(path)
        file.parent.mkdir(parents=True, exist_ok=True)

        lines = [
            "title = {0}".format(quote(self.title)),
            "layout = {0}".format(quote(self.layout)),
            "format = {0}".format(self.format),
            "per_author = {0}".format(boolean(self.per_author)),
            "sync = {0}".format(boolean(self.sync)),
        ]

        if self.remote:
            lines.append("remote = {0}".format(quote(self.remote)))

        if self.branch:
            lines.append("branch = {0}".format(quote(self.branch)))

        file.write_text("\n".join(lines) + "\n", encoding="utf-8")

        return file


class Diary:

    def __init__(self, name: str, path):
        self.name = name
        self.path = Path(path)
        self._config: DiaryConfig | None = None

    @property
    def config(self) -> DiaryConfig:
        if self._config is None:
            if not self.path.is_dir():
                raise JotlogError("diary {0!r} is missing: {1} does not exist".format(
                    self.name, self.path))
            self._config = DiaryConfig.load(self.path)
        return self._config

    @property
    def root_dir(self) -> Path:
        return self.path / LAYOUTS[self.config.layout]

    def author(self) -> str:
        """Who is writing: JOTLOG_AUTHOR, else git's user.name, else $USER."""

        return (
            os.environ.get("JOTLOG_AUTHOR")
            or gitops.user_name(self.path)
            or os.environ.get("USER")
            or os.environ.get("USERNAME")
            or "unknown"
        )

    def journal_path(self, date: str, author: str | None = None) -> Path:
        suffix = "-" + entries.slugify(author, default="author") if author else ""

        return self.root_dir / date[0:4] / date[5:7] / "{0}{1}.md".format(date, suffix)

    def record_path(self, when: datetime.datetime, title: str) -> Path:
        folder = self.root_dir / "{0:%Y}".format(when) / "{0:%m}".format(when)
        base = "{0:%Y-%m-%dT%H%M}-{1}".format(when, entries.slugify(title))

        path = folder / (base + ".md")
        n = 2

        while path.exists():
            path = folder / "{0}-{1}.md".format(base, n)
            n += 1

        return path

    def entry_files(self) -> list[Path]:
        return entries.entry_files(self.root_dir)

    def entries(self) -> list[entries.Entry]:
        """Every entry, oldest first.

        Ordered by date, then by when it was first saved (so two records
        made in the same minute stay in the order they were made), then
        by filename.
        """

        loaded = [entries.Entry.load(p) for p in self.entry_files()]

        return sorted(
            loaded,
            key=lambda e: (e.date, str(e.meta.get("inserted") or ""), e.path.name))
