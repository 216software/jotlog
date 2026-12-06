import os
import stat
import sys

import pytest

from conftest import git

from jotlog import config


# ---- managing diaries -------------------------------------------------

def test_init_creates_a_committed_registered_diary(tmp_path, jot):
    code, out, err = jot("init", "journal", "--path", str(tmp_path / "journal"))

    assert code == 0, err
    assert (tmp_path / "journal/.jotlog/config.toml").is_file()
    assert (tmp_path / "journal/README.md").is_file()
    assert git(tmp_path / "journal", "log", "--format=%s") == "Start the diary"
    assert git(tmp_path / "journal", "status", "--porcelain") == ""
    assert config.load_registry().default == "journal"


def test_init_defaults_to_a_folder_named_after_the_diary(tmp_path, jot):
    code, out, err = jot("init", "garden")

    assert code == 0, err
    assert (tmp_path / "garden-jotlog/.jotlog/config.toml").is_file()
    assert "garden" in config.load_registry().diaries


@pytest.mark.parametrize("name", ["jotlog", "devlog-jotlog", "myjotlog", "JotLogNotes"])
def test_init_does_not_add_the_suffix_to_a_name_that_mentions_jotlog(tmp_path, jot, name):
    assert jot("init", name)[0] == 0
    assert (tmp_path / name / ".jotlog/config.toml").is_file()


def test_list_drops_the_suffix_and_commands_accept_either_name(tmp_path, jot):
    jot("init", "devlog-jotlog")
    jot("init", "garden")

    out = jot("list")[1]
    names = [line.split()[1] if line.startswith("*") else line.split()[0]
             for line in out.splitlines()[1:]]

    assert names == ["devlog", "garden"]
    assert jot("list", "--paths")[1].startswith("devlog-jotlog\t")   # exact, for scripts

    assert jot("where", "devlog")[1].strip().endswith("devlog-jotlog")
    assert jot("default", "devlog")[0] == 0
    assert config.load_registry().default == "devlog-jotlog"
    assert jot("remove", "devlog")[0] == 0
    assert "devlog-jotlog" not in config.load_registry().diaries


def test_list_keeps_the_suffix_when_the_short_name_is_another_diary(tmp_path, jot):
    jot("init", "notes", "--path", str(tmp_path / "a"))
    jot("init", "notes-jotlog", "--path", str(tmp_path / "b"))

    out = jot("list")[1]

    assert "notes-jotlog" in out
    assert jot("where", "notes")[1].strip() == str((tmp_path / "a").resolve())


def test_init_refuses_a_nonempty_folder_and_a_duplicate_name(tmp_path, jot, make_diary):
    make_diary("one")
    (tmp_path / "busy").mkdir()
    (tmp_path / "busy/file").write_text("x")

    assert jot("init", "two", "--path", str(tmp_path / "busy"))[0] == 1
    assert "isn't empty" in jot("init", "two", "--path", str(tmp_path / "busy"))[2]

    code, out, err = jot("init", "one", "--path", str(tmp_path / "other"))

    assert code == 1
    assert "registry" in err and "already has a diary named 'one'" in err
    assert "is still a diary" in err and "jotlog remove one" in err


def test_init_explains_a_leftover_registry_entry(tmp_path, jot, make_diary):
    import shutil

    shutil.rmtree(make_diary("gone"))

    code, out, err = jot("init", "gone", "--path", str(tmp_path / "gone"))

    assert code == 1
    assert "already has a diary named 'gone'" in err
    assert "missing" in err and "jotlog remove gone" in err

    assert jot("remove", "gone")[0] == 0
    assert jot("init", "gone", "--path", str(tmp_path / "gone"))[0] == 0


def test_init_notices_a_registered_folder_that_is_no_longer_a_diary(tmp_path, jot,
                                                                    make_diary):
    import shutil

    shutil.rmtree(make_diary("emptied") / ".jotlog")

    code, out, err = jot("init", "emptied", "--path", str(tmp_path / "elsewhere"))

    assert code == 1
    assert "isn't a diary any more" in err


def test_list_shows_every_diary_with_state(tmp_path, jot, make_diary):
    make_diary("journal")
    make_diary("rentals", "--layout", "log")

    jot("new", "-d", "journal", "-m", "hello")

    code, out, err = jot("list")

    assert code == 0, err
    lines = out.splitlines()
    assert lines[0].split()[:3] == ["NAME", "LAYOUT", "LAST"]
    assert any(l.startswith("* journal") and "2026-03-04" in l for l in lines)
    assert any(l.startswith("  rentals") and "log" in l for l in lines)
    assert all("clean" in l for l in lines[1:])


def test_list_flags_uncommitted_work_and_missing_folders(tmp_path, jot, make_diary):
    path = make_diary("journal")
    (path / "scratch.txt").write_text("x")
    config.register("ghost", tmp_path / "ghost")

    out = jot("list")[1]

    assert "uncommitted" in out
    assert "missing" in out


def test_list_paths_is_for_scripts(tmp_path, jot, make_diary):
    path = make_diary("journal")

    assert jot("list", "--paths")[1] == "journal\t{0}\n".format(path.resolve())


def test_list_with_no_diaries_says_how_to_start(jot):
    assert "jotlog init" in jot("list")[1]


def test_where_prints_just_the_path(tmp_path, jot, make_diary):
    path = make_diary("journal")

    assert jot("where", "journal")[1] == str(path.resolve()) + "\n"


def test_add_adopts_an_existing_folder_of_entries(tmp_path, jot):
    folder = tmp_path / "old-diary"
    (folder / "entries/2025/01").mkdir(parents=True)
    (folder / "entries/2025/01/2025-01-02.md").write_text("---\ndate: 2025-01-02\n---\n\nHello.\n")

    code, out, err = jot("add", str(folder), "--name", "old")

    assert code == 0, err
    assert (folder / ".jotlog/config.toml").is_file()
    assert "Commit it" in out
    assert jot("show", "-d", "old")[1] == "Hello.\n"


def test_remove_forgets_but_never_deletes(tmp_path, jot, make_diary):
    path = make_diary("journal")

    code, out, err = jot("remove", "journal")

    assert code == 0
    assert path.is_dir()
    assert jot("list")[1].startswith("No diaries")


def test_default_changes_which_diary_is_used(tmp_path, jot, make_diary):
    make_diary("one")
    make_diary("two")

    jot("new", "-m", "goes to one")
    jot("default", "two")
    jot("new", "-m", "goes to two")

    assert "goes to one" in jot("show", "-d", "one")[1]
    assert "goes to two" in jot("show", "-d", "two")[1]


def test_running_inside_a_diary_selects_it(tmp_path, jot, make_diary, monkeypatch):
    make_diary("one")
    two = make_diary("two")

    monkeypatch.chdir(two)
    jot("new", "-m", "from inside two")

    assert (two / "entries/2026/03/2026-03-04.md").exists()
    assert not (tmp_path / "one/entries").exists()


def test_errors_exit_nonzero_without_a_traceback(jot, make_diary):
    code, out, err = jot("show", "-d", "nope")

    assert code == 1
    assert err.startswith("jotlog: error:")
    assert "Traceback" not in err


# ---- journal layout ---------------------------------------------------

def test_new_message_creates_and_commits_todays_entry(tmp_path, jot, make_diary):
    path = make_diary("journal")

    code, out, err = jot("new", "-m", "Planted tomatoes.")

    assert code == 0, err
    text = (path / "entries/2026/03/2026-03-04.md").read_text()
    assert text.startswith("---\ndate: 2026-03-04\n")
    assert "Wed Mar 04, 2026 09:30 AM" in text
    assert text.endswith("Planted tomatoes.\n")
    assert git(path, "log", "-1", "--format=%s") == "Add entry for 2026-03-04"
    assert git(path, "status", "--porcelain") == ""


def test_new_message_appends_to_an_existing_entry(tmp_path, jot, make_diary):
    path = make_diary("journal")

    jot("new", "-m", "morning")
    jot("new", "-m", "evening")

    body = jot("show")[1]

    assert body.index("morning") < body.index("evening")
    assert git(path, "log", "-1", "--format=%s") == "Update entry for 2026-03-04"
    assert git(path, "rev-list", "--count", "HEAD") == "3"


def test_new_with_the_editor_saves_what_was_typed(tmp_path, jot, make_diary, editor):
    path = make_diary("journal")
    editor("A real thought.\n")

    code, out, err = jot("new")

    assert code == 0, err
    assert "A real thought." in (path / "entries/2026/03/2026-03-04.md").read_text()
    assert git(path, "log", "-1", "--format=%s") == "Add entry for 2026-03-04"


def test_quitting_the_editor_without_writing_leaves_nothing(tmp_path, jot, make_diary, editor):
    path = make_diary("journal")
    editor("")

    code, out, err = jot("new")

    assert code == 0
    assert "Nothing written" in out
    assert not (path / "entries").exists()
    assert git(path, "rev-list", "--count", "HEAD") == "1"


def test_reopening_an_entry_without_changes_makes_no_commit(tmp_path, jot, make_diary, editor):
    path = make_diary("journal")
    jot("new", "-m", "once")
    editor("")

    jot("new")

    assert git(path, "rev-list", "--count", "HEAD") == "2"


def test_a_failing_editor_removes_the_empty_new_file(tmp_path, jot, make_diary, monkeypatch):
    path = make_diary("journal")
    monkeypatch.setenv("VISUAL", "false")

    code, out, err = jot("new")

    assert code == 1
    assert "editor exited" in err
    assert not list(path.rglob("2026-03-04*"))


def test_new_for_another_date(tmp_path, jot, make_diary):
    path = make_diary("journal")

    jot("new", "--date", "2025-12-25", "-m", "holiday")

    assert (path / "entries/2025/12/2025-12-25.md").exists()
    assert jot("new", "--date", "25/12/2025", "-m", "x")[0] == 1


def test_show_recent_and_search_on_a_journal(tmp_path, jot, make_diary):
    make_diary("journal")

    for day, text in (("2026-03-01", "Fixed the FENCE today."),
                      ("2026-03-02", "Rain all day."),
                      ("2026-03-03", "Bought a new fence post.")):
        jot("new", "--date", day, "-m", text)

    assert jot("show")[1].endswith("Bought a new fence post.\n")
    assert jot("show", "2026-03-02")[1].endswith("Rain all day.\n")
    assert jot("show", "--raw", "2026-03-02")[1].startswith("---\ndate: 2026-03-02")
    assert jot("show", "1999-01-01")[0] == 1

    recent = jot("recent", "-n", "2")[1].splitlines()
    assert [r.split()[0] for r in recent] == ["2026-03-02", "2026-03-03"]
    assert "words" in recent[0]

    found = jot("search", "fence")[1].splitlines()
    assert [r.split()[0] for r in found] == ["2026-03-03", "2026-03-01"]

    assert jot("search", "fence", "--limit", "1")[1].count("2026") == 1
    assert jot("search", "fence", "--offset", "1")[1].startswith("2026-03-01")
    assert jot("search", "zebra")[1] == ""
    assert "..." in jot("search", "rain", "-C")[1] or "Rain all day" in jot("search", "rain", "-C")[1]
    assert jot("search", "fen.e", "--regex")[1].count("2026") == 2
    assert jot("search", "fen.e")[1] == ""
    assert jot("search", "(", "--regex")[0] == 1


def test_per_author_diaries_keep_each_authors_day_separate(tmp_path, jot, make_diary, monkeypatch):
    path = make_diary("shared", "--per-author")

    jot("new", "-m", "alice was here")
    monkeypatch.setenv("JOTLOG_AUTHOR", "bob")
    jot("new", "-m", "bob was here")

    assert (path / "entries/2026/03/2026-03-04-alice.md").exists()
    assert (path / "entries/2026/03/2026-03-04-bob.md").exists()
    assert "author: bob" in (path / "entries/2026/03/2026-03-04-bob.md").read_text()

    shown = jot("show")[1]
    assert "alice was here" in shown and "bob was here" in shown


# ---- log layout -------------------------------------------------------

def test_new_record_writes_structured_front_matter(tmp_path, jot, make_diary):
    path = make_diary("rentals", "--layout", "log")

    code, out, err = jot(
        "new", "Rent received unit 2B",
        "--type", "rent", "--tag", "income", "--tag", "unit-2b",
        "--field", "amount=1200", "--field", "unit=2B", "--field", "late=false",
        "-m", "Paid by bank transfer.")

    assert code == 0, err
    record = path / "records/2026/03/2026-03-04T0930-rent-received-unit-2b.md"
    text = record.read_text()

    assert "title: Rent received unit 2B" in text
    assert "type: rent" in text
    assert "amount: 1200" in text
    assert "late: false" in text
    assert "- income" in text
    assert text.endswith("Paid by bank transfer.\n")
    assert git(path, "log", "-1", "--format=%s") == "Add record: Rent received unit 2B"


def test_records_with_the_same_title_and_minute_do_not_overwrite(tmp_path, jot, make_diary):
    path = make_diary("rentals", "--layout", "log")

    jot("new", "Leak")
    jot("new", "Leak")

    assert len(list((path / "records").rglob("*.md"))) == 2


def test_records_made_in_the_same_minute_stay_in_the_order_they_were_made(
        tmp_path, jot, make_diary, monkeypatch):
    make_diary("rentals", "--layout", "log")

    # "Zebra" sorts after "Alpha" by name, but is made first
    monkeypatch.setenv("JOTLOG_NOW", "2026-03-04T09:30:01")
    jot("new", "Zebra")
    monkeypatch.setenv("JOTLOG_NOW", "2026-03-04T09:30:05")
    jot("new", "Alpha")

    titles = [line.split()[-1] for line in jot("recent")[1].splitlines()]

    assert titles == ["Zebra", "Alpha"]
    assert jot("show")[1].startswith("Alpha\n")


def test_log_layout_needs_a_title_and_sane_fields(tmp_path, jot, make_diary):
    make_diary("rentals", "--layout", "log")

    assert "give it a title" in jot("new", "-m", "no title")[2]
    assert "KEY=VALUE" in jot("new", "T", "--field", "oops")[2]
    assert "already set" in jot("new", "T", "--field", "title=other")[2]


def test_log_show_recent_search(tmp_path, jot, make_diary):
    make_diary("rentals", "--layout", "log")

    jot("new", "Gate repaired", "--type", "repair", "--field", "cost=85", "--date", "2026-03-01")
    jot("new", "Rent received", "--type", "rent", "--field", "amount=1200", "--date", "2026-03-02")

    shown = jot("show")[1]
    assert shown.startswith("Rent received\n")
    assert "amount: 1200" in shown
    assert "inserted" not in shown

    assert "Gate repaired" in jot("show", "2026-03-01")[1]

    recent = jot("recent")[1].splitlines()
    assert recent[0].split()[:2] == ["2026-03-01", "repair"]
    assert recent[1].endswith("Rent received")

    assert jot("search", "gate")[1].count("\n") == 1
    assert "2026-03-02" in jot("search", "rent")[1]


def test_editing_a_new_record(tmp_path, jot, make_diary, editor):
    path = make_diary("rentals", "--layout", "log")
    editor("Plumber came at 3pm.\n")

    jot("new", "Plumber visit", "--edit")

    record = next((path / "records").rglob("*.md"))
    assert "Plumber came at 3pm." in record.read_text()


# ---- extensions -------------------------------------------------------

def test_unknown_command_runs_a_jotlog_dash_program_from_path(tmp_path, jot, monkeypatch):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    tool = bindir / "jotlog-hello"
    tool.write_text("#!{0}\nimport sys\nprint('hello', *sys.argv[1:])\nsys.exit(7)\n".format(sys.executable))
    tool.chmod(tool.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", str(bindir) + os.pathsep + os.environ["PATH"])

    from jotlog import cli

    assert cli.main(["hello", "world"]) == 7


def test_help_matches_dash_h(jot, capsys):
    code, out, err = jot("help")
    assert code == 0 and "COMMAND" in out

    for argv, topic in ((["-h"], []), (["new", "-h"], ["new"])):
        with pytest.raises(SystemExit):
            jot(*argv)
        dash_h = capsys.readouterr().out

        assert jot("help", *topic)[1] == dash_h


def test_help_for_an_add_on_command_and_an_unknown_one(tmp_path, jot, monkeypatch):
    script = tmp_path / "bin" / "jotlog-report"
    script.parent.mkdir()
    script.write_text("#!/bin/sh\necho \"report help: $*\"\n")
    script.chmod(0o755)
    monkeypatch.setenv("PATH", "{0}:{1}".format(script.parent, os.environ["PATH"]))

    assert jot("help", "report")[0] == 0     # its output goes straight to the terminal

    code, out, err = jot("help", "nope")
    assert code == 1
    assert "no command named 'nope'" in err and "new" in err


@pytest.fixture
def typed_records(jot, make_diary, monkeypatch):
    make_diary("rentals", "--layout", "log")

    for when, title, kind in (
            ("2026-03-01T09:00", "Rent 2B", "rent"),
            ("2026-03-02T09:00", "Gate hinge 2B", "repair"),
            ("2026-04-01T09:00", "Rent 2B April", "Rent"),
            ("2026-04-03T09:00", "Called the plumber", None)):
        monkeypatch.setenv("JOTLOG_NOW", when)
        assert jot("new", title, *(["--type", kind] if kind else []))[0] == 0


def test_types_counts_each_spelling_and_the_untyped(typed_records, jot):
    code, out, err = jot("types")

    assert code == 0, err
    assert out.splitlines() == [
        "COUNT  TYPE    LAST",
        "    1  rent    2026-03-01",
        "    1  Rent    2026-04-01",
        "    1  repair  2026-03-02",
        "    1  (none)  -",
    ]


def test_types_with_none_yet(jot, make_diary):
    make_diary("rentals", "--layout", "log")

    assert "No types used yet" in jot("types")[1]


def test_recent_and_search_filter_by_type_in_any_case(typed_records, jot):
    out = jot("recent", "--type", "RENT")[1]
    assert "Rent 2B" in out and "Rent 2B April" in out and "Gate" not in out

    out = jot("recent", "--type", "rent", "--type", "repair")[1]
    assert len(out.splitlines()) == 3 and "plumber" not in out

    out = jot("search", "2b", "--type", "repair")[1]
    assert out.splitlines() == ["2026-03-02  repair        Gate hinge 2B"]
