# jotlog

A simple plain-text log of the things that happen, for your life or your projects.

Each entry is a small markdown file. A diary is just a folder of them. You can
keep as many diaries as you like (a personal journal, a log of repairs and
rent payments for a rental property, a lab notebook), and several people can
write to the same one. Syncing between machines is built in and uses git, but
the files are the product: you can read, grep, edit and back them up with any
tool you already have.

```
$ jotlog list
NAME       LAYOUT   LAST ENTRY  STATE        PATH                REMOTE
* journal  journal  2026-03-04  clean        ~/diaries/journal   git@example.com:me/journal.git
  rentals  log      2026-03-02  1 to push    ~/diaries/rentals   git@example.com:me/rentals.git
  garden   journal  2026-02-11  clean        ~/diaries/garden    -
```

## Install

jotlog needs Python 3.11 or newer and `git`.

```
git clone https://github.com/216software/jotlog.git
cd jotlog
pipx install .          # or: pip install .
```

## Quick start

```
jotlog init journal              # create a diary in ./journal-jotlog and register it
jotlog new                       # opens $EDITOR on today's entry
jotlog new -m "Planted tomatoes" # or add a line without opening an editor
jotlog recent                    # what you wrote lately
jotlog search tomatoes           # find it again
jotlog show 2026-03-04           # read one back
```

Add a remote when you want a copy elsewhere or want to share:

```
jotlog init journal --remote git@example.com:me/journal.git
jotlog sync                      # publish
# on another machine:
jotlog clone git@example.com:me/journal.git
```

## Two layouts

**`journal`** (the default) keeps **one file per day**, which you edit over the
course of the day:

```
entries/2026/03/2026-03-04.md
```

**`log`** keeps **one file per record**. Records are added and never edited by
anyone else, so any number of people can add them at the same time without
ever conflicting. Use it for things that happen: maintenance calls, payments,
deliveries, experiments.

```
jotlog init rentals --layout log
jotlog new "Rent received, unit 2B" --type rent --field amount=1200 --field unit=2B
jotlog new "Gate hinge repaired" --type repair --tag outdoor -m "Replaced both hinges."
jotlog recent
jotlog search hinge
```

```
records/2026/03/2026-03-04T0930-rent-received-unit-2b.md
```

`--field KEY=VALUE` stores extra structured data in the record's front matter.
Numbers and booleans are stored as numbers and booleans.

`--type` is any word you like; there is no fixed list. `jotlog types` shows the
ones a diary uses (handy for spotting `repair` next to `repairs`), and
`jotlog recent --type rent` or `jotlog search hinge --type repair` narrows to
one type, in any case. `--type` may be repeated to include several.

## Many diaries

jotlog keeps a small list of your diaries on each machine, in
`~/.config/jotlog/config.toml` (or `$XDG_CONFIG_HOME/jotlog/`). It records
only each diary's **name and where it lives on this machine**; everything else
(remote address, what is unpushed, layout) is read from the diary itself, so it
can't go stale. It is not synced, because every machine keeps its clones in
different places.

A command applies to the first of these that exists:

1. `-d NAME` / `--diary NAME`
2. the `JOTLOG_DIARY` environment variable
3. the diary whose folder you are currently inside, or the diary named by a
   `.jotlog.toml` in the current folder or one above it (the nearest wins; see
   [A diary inside a project](#a-diary-inside-a-project))
4. the default diary (`jotlog default NAME`)
5. the only diary you have

`jotlog init NAME` puts the diary in a folder named `NAME-jotlog` (or just
`NAME`, if the name already has "jotlog" in it), so in a project it is plain
which folder is jotlog's. `--path` puts it anywhere you like instead.
`jotlog list` shows names without the `-jotlog` ending, and every command
accepts a name with or without it: `-d devlog` and `-d devlog-jotlog` mean the
same diary.

| Command | What it does |
| --- | --- |
| `jotlog init NAME` | create a diary in `./NAME-jotlog` (`--layout`, `--per-author`, `--remote URL`, `--path`) |
| `jotlog clone URL` | copy a diary from a remote and register it |
| `jotlog add PATH` | register a folder you already have; adds settings if it has none |
| `jotlog remove NAME` | forget a diary (never deletes files) |
| `jotlog default NAME` | choose the default diary |
| `jotlog list` | list diaries with layout, last entry, state and remote (`jotlog-list` also works; `--fetch` checks remotes first) |
| `jotlog where [NAME]` | print a diary's folder, e.g. `cd "$(jotlog where rentals)"` |
| `jotlog new` | add an entry or record |
| `jotlog show [REF]` | show the latest entry, or one by date or filename start (`--raw` for the file) |
| `jotlog recent [-n N]` | list recent entries (`--type KIND` for one type only) |
| `jotlog search PATTERN` | case-insensitive search (`--regex`, `-C` for context, `--limit`, `--offset`, `--type KIND`) |
| `jotlog types` | list the record types a diary uses, with how many and when last used |
| `jotlog sync` | pull, then push |
| `jotlog help [COMMAND]` | show help, for jotlog or for one command (same as `-h`) |

Unknown commands run an executable named `jotlog-<command>` from your `PATH`,
the way git does, so you can add your own (`jotlog report` runs `jotlog-report`).

## Sharing and several authors

* A diary syncs with its `origin` remote (or the remote named in its settings).
  `jotlog new` pulls first and pushes afterwards. A diary with no remote just
  works locally. `--offline` skips syncing for one command.
* If `jotlog new` can't pull (the network is down, say), it stops with an error
  before writing anything, so you don't write on top of a stale copy. Use
  `--offline` to write anyway, then run `jotlog sync` later.
* If only the push fails, your entry is still saved and committed; jotlog warns
  and you run `jotlog sync` later.
* Anyone who can push to the repository can write to the diary. Access control
  is whatever your git host provides, so for shared diaries use a private
  repository. Entries are not encrypted.
* **`journal` with `--per-author`** gives each person their own file per day
  (`2026-03-04-alice.md`, `2026-03-04-bob.md`), so same-day writing never
  conflicts. The author is `$JOTLOG_AUTHOR`, else git's `user.name`, else `$USER`.
* **`log`** needs no special setting: every record is its own file.

## A diary inside a project

A diary can live in a folder of a repository you already have, such as a
development log kept next to a project's code:

```
cd ~/src/myproject
jotlog init devlog
```

This creates `devlog-jotlog/`. jotlog sees that it is inside an existing git
repository, so it doesn't start a new one. Entries are committed to the project's repository, on
whatever branch is checked out, and sync with the project's remote. Each
commit contains only the entry, never your other changes.

`init` also adds a `.jotlog.toml` at the top of the repository, pointing to
the diary:

```toml
diary = "devlog-jotlog"    # relative to this file
```

It is committed with the project, so `jotlog new` run anywhere in the project
(in `src/`, say) uses the project's diary, on every clone, even where the
diary isn't registered. If the project already has a `.jotlog.toml`, `init`
leaves it alone. If it points to a folder that isn't a diary, jotlog stops with
an error rather than falling back to your default diary.

Because the diary shares the repository with your code, syncing holds back
whenever it would also move your work. If it has to hold back a pull,
`jotlog new` stops without writing (`--offline` overrides); if a push, it warns
(the entry is still saved and committed):

* it **pulls only by fast-forward**, and not at all while files outside the
  diary have uncommitted changes, so it never merges or rebases your code. In
  that case it fetches, and holds back only if the remote has new commits;
* it **pushes only when every unpushed commit is the diary's own**, so your
  code is never published before you push it yourself. Entries held back this
  way go out the next time you `git push`;
* it **pushes only to a branch the remote already has**. Entries written on a
  branch you haven't pushed stay with that branch.

A folder that isn't in any git repository works too (`jotlog add PATH`): entries
are saved as files, with no commits and no syncing.

## Files

An entry is markdown with a YAML front matter block:

```
---
date: 2026-03-04
title: Rent received, unit 2B     # log layout
type: rent
amount: 1200
author: alice
inserted: '2026-03-04 14:30:00'   # when it was first saved, UTC
---

Paid by bank transfer.
```

Everything after the front matter is the entry. A diary's own settings live in
`.jotlog/config.toml` inside it, so they travel to every clone:

```toml
title = "Rental property"
layout = "log"          # or "journal"
per_author = false      # journal only: one file per author per day
sync = true             # false: never pull or push
remote = "origin"       # optional: which git remote to sync with
branch = "main"         # optional: default is the current branch
format = 1
```

Set `$VISUAL` or `$EDITOR` to choose your editor (default: `vim`, then `vi`).

## Design notes

* **Files are the source of truth.** There is no database, so there is nothing
  binary to merge, and no history grows out of control.
* **git is an implementation detail.** Everything jotlog needs from storage
  and syncing lives in `src/jotlog/gitops.py` behind a handful of functions
  (commit these paths, pull, push, status). The rest of the code never calls git.
* **Small and boring on purpose.** One dependency (PyYAML), plain files, and
  no daemon.

## Development

```
pip install -e ".[test]"
pytest
```

Tests use temporary folders, a throwaway git identity and a local bare repository
as the "remote"; they never touch your real diaries or config.
## License

MIT. See [LICENSE](https://github.com/216software/jotlog/blob/main/LICENSE).
