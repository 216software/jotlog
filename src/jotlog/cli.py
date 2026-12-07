"""The jotlog command line."""

from __future__ import annotations

import argparse
import datetime
import logging
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

from . import __version__, clock, config, entries, gitops, sync
from .diary import LAYOUTS, Diary, DiaryConfig, config_file, pointer_file, write_pointer
from .errors import JotlogError, RemoteUnreachable, SyncDeferred

log = logging.getLogger("jotlog")


def warn(message: str) -> None:
    print("jotlog: warning: {0}".format(message), file=sys.stderr)

EPILOG = """\
Which diary does a command use?  In order: -d NAME, $JOTLOG_DIARY, the
diary whose folder you are inside (or the one a project's .jotlog.toml
points to), the default diary (`jotlog default`), or the only diary you
have.
"""


# --------------------------------------------------------------------
# helpers

def parse_date(text: str | None) -> datetime.date:
    if not text:
        return clock.now().date()

    try:
        return datetime.date.fromisoformat(text)

    except ValueError:
        raise JotlogError("bad date {0!r}: use YYYY-MM-DD".format(text))


def get_diary(args) -> Diary:
    name, path = config.resolve_diary(getattr(args, "diary", None))
    diary = Diary(name, path)
    diary.config  # fail early, with a clear message, if this isn't a diary
    return diary


def home_relative(path) -> str:
    text = str(path)
    home = str(Path.home())

    if text == home or text.startswith(home + os.sep):
        return "~" + text[len(home):]

    return text


def editor_command(path, jump_to_end: bool = False) -> list[str]:
    raw = os.environ.get("VISUAL") or os.environ.get("EDITOR")

    if raw:
        cmd = shlex.split(raw)

    else:
        found = shutil.which("vim") or shutil.which("vi")

        if not found:
            raise JotlogError("no editor found: set $VISUAL or $EDITOR")

        cmd = [found]

    if jump_to_end and Path(cmd[0]).name in ("vim", "vi", "nvim"):
        cmd.append("+")

    return cmd + [str(path)]


def open_editor(path, jump_to_end: bool = False) -> None:
    cmd = editor_command(path, jump_to_end)

    try:
        subprocess.run(cmd, check=True)

    except FileNotFoundError:
        raise JotlogError("can't run the editor {0!r}".format(cmd[0]))

    except subprocess.CalledProcessError as exc:
        raise JotlogError("the editor exited with status {0}".format(exc.returncode))


def discard(path: Path, diary_root: Path) -> None:
    """Delete a file we just made, and any folders that leaves empty."""

    path.unlink()

    for parent in path.parents:
        if parent == diary_root or not parent.is_relative_to(diary_root):
            break

        try:
            parent.rmdir()

        except OSError:
            break


def emit(text: str) -> None:
    """Print text, through a pager if it's long and we're on a terminal."""

    if sys.stdout.isatty() and text.count("\n") > shutil.get_terminal_size().lines - 2:
        pager = os.environ.get("PAGER") or ("less" if shutil.which("less") else None)

        if pager:
            try:
                proc = subprocess.Popen(shlex.split(pager), stdin=subprocess.PIPE, text=True)
                proc.communicate(text)
                return

            except (OSError, BrokenPipeError):
                pass

    sys.stdout.write(text)


def parse_field_value(text: str):
    """--field amount=1200 gives a number, paid=true a boolean, and so on."""

    try:
        value = yaml.safe_load(text)

    except yaml.YAMLError:
        return text

    if isinstance(value, (dict, list)):
        return text

    return value if value is not None else ""


def format_entry(entry: entries.Entry, layout: str) -> str:
    if layout == "journal":
        return entry.body

    lines = [entry.title or entry.path.stem]

    for key, value in entry.meta.items():
        if key in ("title", "inserted"):
            continue

        if isinstance(value, list):
            value = ", ".join(str(v) for v in value)

        lines.append("{0}: {1}".format(key, value))

    return "\n".join(lines) + "\n\n" + entry.body


def row_text(entry: entries.Entry, layout: str) -> str:
    if layout == "journal":
        text = "{0}  {1:>6} words".format(entry.date, entry.words)

        if entry.author:
            text += "  " + entry.author

        return text

    return "{0}  {1:<12}  {2}".format(entry.date, entry.kind or "-", entry.title)


# --------------------------------------------------------------------
# managing diaries

DIARY_README = """\
# {title}

This folder is a [jotlog](https://pypi.org/project/jotlog/) diary
({layout} layout).  Entries are plain markdown files in `{folder}/`, so
you can read and edit them with any tool.

    jotlog new       # add to the diary
    jotlog recent    # what was added lately
    jotlog search X  # find something
    jotlog sync      # share with the remote, if there is one
"""


def already_registered(name: str, path: Path) -> str:
    """Why `init NAME` can't go ahead when NAME is in the registry, and what to do.

    The registry outlives the folders it lists, so say whether the folder is
    still there: a missing one usually means a leftover entry.
    """

    where = home_relative(path)
    remove = "`jotlog remove {0}`".format(name)

    head = ("the registry ({0}) already has a diary named {1!r}, at {2}.\n".format(
        home_relative(config.config_path()), name, where))

    if not path.exists():
        return head + (
            "That folder is missing, so the entry is probably left over.  "
            "Run {0} to drop it, then try again.".format(remove))

    if not config_file(path).is_file():
        return head + (
            "That folder is there, but it isn't a diary any more.  Run {0} to "
            "drop the entry (it leaves the folder alone), then try again.".format(
                remove))

    return head + (
        "That folder is there and is still a diary.  Choose another name, or "
        "run {0} first if you mean to replace it (it only forgets the diary; "
        "its files stay where they are).".format(remove))


def cmd_init(args) -> int:
    name = config.validate_name(args.name)

    registered = config.load_registry().diaries.get(name)

    if registered is not None:
        raise JotlogError(already_registered(name, registered))

    if args.path:
        path = Path(args.path).expanduser().resolve()

    else:
        path = Path.cwd() / config.folder_name(name)

    if path.exists() and any(path.iterdir()):
        raise JotlogError("{0} already exists and isn't empty".format(path))

    # A diary inside an existing repository (say, a log kept with a project's
    # code) uses that repository instead of starting its own.
    nearest = next(p for p in [path, *path.parents] if p.is_dir())
    shared_root = gitops.repo_root(nearest)

    if shared_root and args.remote:
        raise JotlogError(
            "{0} is inside the git repository at {1}, so the diary will sync "
            "with that repository's remote; leave out --remote".format(
                home_relative(path), home_relative(shared_root)))

    path.mkdir(parents=True, exist_ok=True)

    if not shared_root:
        gitops.init(path)

    cfg = DiaryConfig(
        title=args.title or name,
        layout=args.layout,
        per_author=args.per_author,
    )
    cfg.save(path)

    (path / ".gitignore").write_text("*.swp\n.*.swp\n", encoding="utf-8")
    (path / "README.md").write_text(
        DIARY_README.format(
            title=cfg.title, layout=cfg.layout, folder=LAYOUTS[cfg.layout]),
        encoding="utf-8")

    if args.remote:
        gitops.add_remote(path, "origin", args.remote)

    to_commit = [".jotlog", ".gitignore", "README.md"]

    # In a project's repository, point the project at its new diary, so
    # `jotlog new` anywhere in the project finds it.  Never replace a pointer
    # that is already there: the project may already have chosen a diary.
    pointer = pointer_file(shared_root) if shared_root else None
    pointer_existed = pointer is not None and pointer.exists()

    if pointer and not pointer_existed and shared_root != path.resolve():
        write_pointer(shared_root, path)
        to_commit.append(os.path.relpath(pointer, path))

    gitops.commit_paths(path, to_commit, "Start the diary")

    config.register(name, path, make_default=args.default)

    print("Created diary {0!r} at {1}".format(name, home_relative(path)))

    if shared_root:
        print("It is part of the git repository at {0}: entries are committed "
              "there and sync with its remote.".format(home_relative(shared_root)))

        if pointer_existed:
            print("{0} already names a diary for this project, so it was left "
                  "alone.  Edit it to make jotlog use this one.".format(
                      home_relative(pointer)))

        else:
            print("Added {0}, so jotlog uses this diary anywhere in the "
                  "project.".format(home_relative(pointer)))

    if args.remote:
        print("Remote set to {0}.  Run `jotlog sync -d {1}` to publish it.".format(
            gitops.display_url(args.remote), name))

    return 0


def cmd_clone(args) -> int:
    url = args.url

    if args.path:
        dest = Path(args.path).expanduser().resolve()

    else:
        base = re.sub(r"\.git$", "", url.rstrip("/").rsplit("/", 1)[-1].rsplit(":", 1)[-1])
        dest = Path.cwd() / (base or "diary")

    if dest.exists():
        raise JotlogError("{0} already exists".format(dest))

    dest.parent.mkdir(parents=True, exist_ok=True)

    gitops.clone(url, dest)

    if not config_file(dest).is_file():
        raise JotlogError(
            "cloned to {0}, but it has no {1}.  If it's a plain folder of "
            "entries, adopt it with: jotlog add {0} --layout journal".format(
                dest, ".jotlog/config.toml"))

    cfg = DiaryConfig.load(dest)
    name = args.name or config.slugify_name(cfg.title)

    config.register(name, dest, make_default=args.default)

    print("Cloned {0!r} to {1}".format(name, home_relative(dest)))

    return 0


def cmd_add(args) -> int:
    path = Path(args.path).expanduser().resolve()

    if not path.is_dir():
        raise JotlogError("{0} is not a folder".format(path))

    created = False

    if config_file(path).is_file():
        cfg = DiaryConfig.load(path)

    else:
        cfg = DiaryConfig(
            title=args.name or path.name,
            layout=args.layout,
            per_author=args.per_author,
        )
        cfg.save(path)
        created = True

    name = args.name or config.slugify_name(cfg.title)

    config.register(name, path, make_default=args.default)

    print("Registered {0!r} at {1}".format(name, home_relative(path)))

    if created:
        print("Created {0}/config.toml with the {1} layout.  Commit it so "
              "other clones get the same settings.".format(".jotlog", cfg.layout))

    return 0


def cmd_remove(args) -> int:
    path = config.unregister(args.name)

    print("Forgot {0!r}.  Its files are untouched at {1}".format(
        args.name, home_relative(path)))

    return 0


def cmd_default(args) -> int:
    config.set_default(args.name)

    print("Default diary is now {0!r}".format(args.name))

    return 0


def cmd_where(args) -> int:
    name, path = config.resolve_diary(args.name)

    print(path)

    return 0


def diary_state(path: Path) -> str:
    if not path.is_dir():
        return "missing"

    if not config_file(path).is_file():
        return "not a diary"

    if gitops.repo_root(path) is None:
        return "no git"

    st = gitops.status(path)
    parts = []

    if st["dirty"]:
        parts.append("uncommitted")

    if st["ahead"]:
        parts.append("{0} to push".format(st["ahead"]))

    if st["behind"]:
        parts.append("{0} to pull".format(st["behind"]))

    return ", ".join(parts) or "clean"


def list_name(name: str, reg) -> str:
    """name as `jotlog list` shows it: without a trailing -jotlog, unless that
    is also the name of another diary (then the short name would mean that one).
    """

    short = config.short_name(name)

    return name if short != name and short in reg.diaries else short


def cmd_list(args) -> int:
    reg = config.load_registry()

    if not reg.diaries:
        print("No diaries yet.  Create one with: jotlog init NAME")
        return 0

    if args.paths:
        for name in sorted(reg.diaries):
            print("{0}\t{1}".format(name, reg.diaries[name]))
        return 0

    rows = [("NAME", "LAYOUT", "LAST ENTRY", "STATE", "PATH", "REMOTE")]

    for name in sorted(reg.diaries):
        path = reg.diaries[name]
        layout = last = remote = "-"

        if path.is_dir() and config_file(path).is_file():
            in_git = gitops.repo_root(path) is not None

            if args.fetch and in_git:
                gitops.fetch(path)

            diary = Diary(name, path)

            try:
                layout = diary.config.layout
                files = diary.entry_files()
                last = files[-1].name[:10] if files else "-"

            except JotlogError:
                layout = "?"

            if in_git:
                remotes = gitops.remotes(path)

                if remotes:
                    which = "origin" if "origin" in remotes else remotes[0]
                    remote = gitops.display_url(gitops.remote_url(path, which))

        marker = "*" if name == reg.default else " "

        rows.append((
            "{0} {1}".format(marker, list_name(name, reg)), layout, last,
            diary_state(path), home_relative(path), remote))

    widths = [max(len(r[i]) for r in rows) for i in range(len(rows[0]))]

    for row in rows:
        print("  ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)).rstrip())

    return 0


# --------------------------------------------------------------------
# writing and reading entries

def new_journal(diary: Diary, args):
    """Open (or create) the day's file.  Returns (path, is_new, date) or None."""

    cfg = diary.config
    when = clock.now()
    date = parse_date(args.date).isoformat() if args.date else when.date().isoformat()
    author = diary.author() if cfg.per_author else None
    path = diary.journal_path(date, author)
    header = "{0:%a %b %d, %Y %I:%M %p}\n\n\n".format(when)
    is_new = not path.exists()

    path.parent.mkdir(parents=True, exist_ok=True)

    if is_new:
        meta = {
            "date": datetime.date.fromisoformat(date),
            "inserted": clock.inserted_stamp(),
        }

        if author:
            meta["author"] = author

        text = header

        if args.message:
            text += entries.normalize_body(args.message)

        path.write_text(entries.render(meta, text), encoding="utf-8")

    elif args.message:
        existing = path.read_text(encoding="utf-8")
        gap = "" if existing.endswith("\n") else "\n"

        with path.open("a", encoding="utf-8") as f:
            f.write(gap + "\n" + entries.normalize_body(args.message))

    if args.message:
        return path, is_new, date

    def header_only() -> bool:
        body = entries.split_front_matter(path.read_text(encoding="utf-8"))[1]
        return body.strip() == header.strip()

    try:
        open_editor(path, jump_to_end=True)

    except JotlogError:
        if is_new and header_only():
            discard(path, diary.path)
        raise

    if is_new and header_only():
        discard(path, diary.path)
        return None

    return path, is_new, date


def new_record(diary: Diary, args):
    """Create one record file.  Returns (path, True, date)."""

    if not args.title:
        raise JotlogError(
            "this diary keeps one file per record, so give it a title: "
            "jotlog new \"Fixed the gate\"")

    when = clock.now()

    if args.date:
        when = datetime.datetime.combine(parse_date(args.date), when.time())

    meta = {"date": when.date(), "title": args.title}

    if args.type:
        meta["type"] = args.type

    if args.tag:
        meta["tags"] = list(args.tag)

    meta["author"] = diary.author()
    meta["inserted"] = clock.inserted_stamp()

    for item in args.field or []:
        key, sep, value = item.partition("=")
        key = key.strip()

        if not sep or not key:
            raise JotlogError("--field wants KEY=VALUE, not {0!r}".format(item))

        if key in meta:
            raise JotlogError("{0!r} is already set by another option".format(key))

        meta[key] = parse_field_value(value)

    path = diary.record_path(when, args.title)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        entries.render(meta, entries.normalize_body(args.message or "")),
        encoding="utf-8")

    if args.edit:
        open_editor(path, jump_to_end=True)

    return path, True, when.date().isoformat()


def cmd_new(args) -> int:
    diary = get_diary(args)
    offline = args.offline

    # Writing on top of a stale copy invites a conflict, so if we can't pull,
    # stop before creating or editing anything.
    try:
        sync.pull(diary, offline)

    except (RemoteUnreachable, SyncDeferred) as exc:
        raise JotlogError(
            "can't pull recent edits, so nothing was written: {0}.\n"
            "Fix that and try again, or use --offline to write anyway "
            "(which risks a conflict later).".format(exc))

    if diary.config.layout == "journal":
        result = new_journal(diary, args)

    else:
        result = new_record(diary, args)

    if result is None:
        print("Nothing written.")
        return 0

    path, is_new, date = result
    rel = path.relative_to(diary.path)

    if diary.config.layout == "journal":
        message = "{0} entry for {1}".format("Add" if is_new else "Update", date)

    else:
        message = "Add record: {0}".format(args.title)

    if gitops.repo_root(diary.path) is not None:
        gitops.commit_paths(diary.path, [rel], message)

    print("{0} {1}".format("Added" if is_new else "Updated", rel))

    try:
        sync.push(diary, offline)

    except RemoteUnreachable as exc:
        warn("saved and committed locally, but {0}.  Run `jotlog sync` later.".format(exc))

    except SyncDeferred as exc:
        warn("saved and committed locally, but {0}.".format(exc))

    return 0


def cmd_show(args) -> int:
    diary = get_diary(args)
    files = [e.path for e in diary.entries()]

    if not files:
        raise JotlogError("no entries yet in {0!r}".format(diary.name))

    if args.ref:
        matches = [f for f in files if f.name.startswith(args.ref)]

        if not matches:
            raise JotlogError("no entry matching {0!r}".format(args.ref))

    elif diary.config.layout == "journal":
        latest = files[-1].name[:10]
        matches = [f for f in files if f.name[:10] == latest]

    else:
        matches = [files[-1]]

    out = []

    for f in matches:
        if len(matches) > 1:
            out.append("== {0} ==\n".format(f.relative_to(diary.path)))

        if args.raw:
            out.append(f.read_text(encoding="utf-8"))

        else:
            out.append(format_entry(entries.Entry.load(f), diary.config.layout))

        if len(matches) > 1:
            out.append("\n")

    emit("".join(out))

    return 0


def of_types(entries_, types) -> list:
    """Only the entries whose type is one of types (any case); all if types is empty."""

    if not types:
        return list(entries_)

    wanted = {t.casefold() for t in types}

    return [e for e in entries_ if e.kind.casefold() in wanted]


def cmd_recent(args) -> int:
    diary = get_diary(args)
    layout = diary.config.layout
    found = of_types(diary.entries(), args.type)

    for entry in found[-args.number:] if args.number > 0 else []:
        print(row_text(entry, layout))

    return 0


def cmd_types(args) -> int:
    diary = get_diary(args)
    counts: dict[str, int] = {}
    last: dict[str, str] = {}
    untyped = 0

    for entry in diary.entries():
        if not entry.kind:
            untyped += 1
            continue

        counts[entry.kind] = counts.get(entry.kind, 0) + 1
        last[entry.kind] = max(last.get(entry.kind, ""), str(entry.date))

    if not counts:
        print("No types used yet in {0!r}.  Give a record one with "
              "`jotlog new TITLE --type KIND`.".format(diary.name))
        return 0

    rows = [("COUNT", "TYPE", "LAST")]
    rows += [(str(counts[k]), k, last[k])
             for k in sorted(counts, key=lambda k: (-counts[k], k.casefold()))]

    if untyped:
        rows.append((str(untyped), "(none)", "-"))

    widths = [max(len(r[i]) for r in rows) for i in range(3)]

    for count, kind, date in rows:
        print("{0}  {1}  {2}".format(
            count.rjust(widths[0]), kind.ljust(widths[1]), date).rstrip())

    return 0


def cmd_search(args) -> int:
    diary = get_diary(args)
    layout = diary.config.layout

    try:
        regex = re.compile(
            args.pattern if args.regex else re.escape(args.pattern), re.IGNORECASE)

    except re.error as exc:
        raise JotlogError("bad pattern: {0}".format(exc))

    skipped = shown = 0

    for entry in reversed(of_types(diary.entries(), args.type)):
        text = (entry.title + "\n" + entry.body) if layout == "log" else entry.body
        match = regex.search(text)

        if not match:
            continue

        if skipped < args.offset:
            skipped += 1
            continue

        if shown >= args.limit:
            break

        shown += 1
        print(row_text(entry, layout))

        if args.context:
            start = max(0, match.start() - 30)
            end = min(len(text), match.end() + 30)
            snippet = re.sub(r"\s+", " ", text[start:end]).strip()
            print("  {0}{1}{2}".format(
                "..." if start > 0 else "", snippet, "..." if end < len(text) else ""))

    return 0


def cmd_sync(args) -> int:
    diary = get_diary(args)
    tgt = sync.target(diary)

    if tgt is None:
        print("Nothing to sync with: diary {0!r} has no remote (or sync is off).".format(
            diary.name))
        return 0

    try:
        sync.pull(diary)

    except SyncDeferred as exc:
        warn("{0}.".format(exc))

    sync.push(diary)

    print("Synced {0!r} with {1}/{2}".format(diary.name, *tgt))

    return 0


# --------------------------------------------------------------------
# wiring

def build_parser() -> argparse.ArgumentParser:
    debug = argparse.ArgumentParser(add_help=False)
    debug.add_argument("--debug", action="store_true",
                       help="show what jotlog and git are doing")

    pick = argparse.ArgumentParser(add_help=False)
    pick.add_argument("-d", "--diary", metavar="NAME",
                      help="which diary to use")

    kinds = argparse.ArgumentParser(add_help=False)
    kinds.add_argument("--type", action="append", metavar="KIND",
                       help="only records of this type (any case); may be repeated")

    offline = argparse.ArgumentParser(add_help=False)
    offline.add_argument("--offline", action="store_true",
                         help="don't pull or push")

    parser = argparse.ArgumentParser(
        prog="jotlog",
        description="A simple plain-text log of the things that happen.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version",
                        version="jotlog " + __version__)

    sub = parser.add_subparsers(dest="command", metavar="COMMAND")

    def add(name, func, help, parents=()):
        p = sub.add_parser(name, help=help, description=help,
                           parents=[debug, *parents])
        p.set_defaults(func=func)
        return p

    p = add("init", cmd_init, "create a new diary")
    p.add_argument("name")
    p.add_argument("--path", help="where to create it (default: ./NAME-jotlog, "
                   "or ./NAME if the name already has jotlog in it)")
    p.add_argument("--layout", choices=sorted(LAYOUTS), default="journal",
                   help="journal: one file per day; log: one file per record")
    p.add_argument("--per-author", action="store_true",
                   help="journal layout: a separate file per author each day")
    p.add_argument("--title", help="a longer title for the diary")
    p.add_argument("--remote", metavar="URL", help="add this git remote as 'origin'")
    p.add_argument("--default", action="store_true", help="make it the default diary")

    p = add("clone", cmd_clone, "copy an existing diary from a remote and register it")
    p.add_argument("url")
    p.add_argument("--name", help="name to register it under")
    p.add_argument("--path", help="where to put it (default: ./<repo name>)")
    p.add_argument("--default", action="store_true")

    p = add("add", cmd_add, "register a folder you already have as a diary")
    p.add_argument("path")
    p.add_argument("--name")
    p.add_argument("--layout", choices=sorted(LAYOUTS), default="journal",
                   help="used only if the folder isn't a diary yet")
    p.add_argument("--per-author", action="store_true")
    p.add_argument("--default", action="store_true")

    p = add("remove", cmd_remove, "forget a diary (its files are left alone)")
    p.add_argument("name")

    p = add("default", cmd_default, "choose the default diary")
    p.add_argument("name")

    p = add("list", cmd_list, "list your diaries and where they live")
    p.add_argument("--fetch", action="store_true",
                   help="ask each remote for news first (needs the network)")
    p.add_argument("--paths", action="store_true",
                   help="just print name and path, for scripts")

    p = add("where", cmd_where, "print the folder of a diary")
    p.add_argument("name", nargs="?")

    p = add("new", cmd_new, "add to a diary", parents=[pick, offline])
    p.add_argument("title", nargs="?",
                   help="title of the record (log layout)")
    p.add_argument("--date", metavar="YYYY-MM-DD")
    p.add_argument("-m", "--message", help="the text, instead of opening an editor")
    p.add_argument("--type", help="log layout: kind of record, e.g. repair; any "
                   "word you like (`jotlog types` lists the ones in use)")
    p.add_argument("--tag", action="append", help="log layout: may be repeated")
    p.add_argument("--field", action="append", metavar="KEY=VALUE",
                   help="log layout: extra data, e.g. amount=1200; may be repeated")
    p.add_argument("-e", "--edit", action="store_true",
                   help="log layout: open the new record in your editor")

    p = add("show", cmd_show, "show an entry (the latest by default)", parents=[pick])
    p.add_argument("ref", nargs="?",
                   help="a date, or the start of a filename")
    p.add_argument("--raw", action="store_true", help="include the front matter")

    p = add("recent", cmd_recent, "list recent entries", parents=[pick, kinds])
    p.add_argument("-n", "--number", type=int, default=5)

    p = add("types", cmd_types, "list the record types a diary uses, with counts",
            parents=[pick])

    p = add("search", cmd_search, "search entries", parents=[pick, kinds])
    p.add_argument("pattern")
    p.add_argument("--regex", action="store_true",
                   help="treat the pattern as a regular expression")
    p.add_argument("-C", "--context", action="store_true",
                   help="show some text around the match")
    p.add_argument("--limit", type=int, default=10)
    p.add_argument("--offset", type=int, default=0)

    p = add("sync", cmd_sync, "pull from and push to the diary's remote", parents=[pick])

    p = add("help", cmd_help, "show help for jotlog, or for one command")
    p.add_argument("topic", nargs="?", metavar="COMMAND",
                   help="the command to explain, e.g. new")

    return parser


def cmd_help(args) -> int:
    parser = build_parser()
    commands = parser._subparsers._group_actions[0].choices

    if not args.topic:
        parser.print_help()
        return 0

    if args.topic in commands:
        commands[args.topic].print_help()
        return 0

    # An add-on command (`jotlog-foo`, see main) explains itself.
    external = shutil.which("jotlog-" + args.topic)

    if external:
        return subprocess.call([external, "--help"])

    raise JotlogError("no command named {0!r}.  The commands are: {1}".format(
        args.topic, ", ".join(commands)))


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)

    parser = build_parser()
    commands = set(parser._subparsers._group_actions[0].choices)

    # Like git: an unknown command "foo" runs `jotlog-foo` if there is one.
    if argv and not argv[0].startswith("-") and argv[0] not in commands:
        external = shutil.which("jotlog-" + argv[0])

        if external:
            return subprocess.call([external, *argv[1:]])

    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if getattr(args, "debug", False) else logging.WARNING,
        format="%(name)s: %(message)s")

    if not getattr(args, "func", None):
        parser.print_help()
        return 2

    try:
        return args.func(args)

    except JotlogError as exc:
        print("jotlog: error: {0}".format(exc), file=sys.stderr)
        return 1

    except KeyboardInterrupt:
        return 130


def list_main() -> int:
    """Entry point for the `jotlog-list` command."""

    return main(["list", *sys.argv[1:]])


if __name__ == "__main__":
    sys.exit(main())
