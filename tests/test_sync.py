from conftest import git

from jotlog import config


def test_a_diary_without_a_remote_just_works(tmp_path, jot, make_diary):
    path = make_diary("solo")

    code, out, err = jot("new", "-m", "no network needed")

    assert code == 0, err
    assert git(path, "rev-list", "--count", "HEAD") == "2"
    assert "no remote" in jot("sync", "-d", "solo")[1]


def test_init_with_remote_then_sync_publishes_everything(tmp_path, jot, bare_remote):
    path = tmp_path / "a"
    jot("init", "a", "--path", str(path), "--remote", str(bare_remote))

    assert jot("sync", "-d", "a")[0] == 0
    assert git(bare_remote, "rev-list", "--count", "main") == "1"

    jot("new", "-d", "a", "-m", "first")

    assert git(bare_remote, "rev-list", "--count", "main") == "2"


def test_clone_registers_a_copy_and_it_stays_in_step(tmp_path, jot, bare_remote):
    jot("init", "a", "--path", str(tmp_path / "a"), "--remote", str(bare_remote))
    jot("sync", "-d", "a")

    code, out, err = jot("clone", str(bare_remote), "--path", str(tmp_path / "b"), "--name", "b")

    assert code == 0, err
    assert config.load_registry().diaries["b"] == (tmp_path / "b").resolve()

    jot("new", "-d", "a", "-m", "written on a")
    jot("sync", "-d", "b")

    assert "written on a" in jot("show", "-d", "b")[1]


def test_two_authors_on_the_same_day_do_not_conflict(tmp_path, jot, bare_remote, monkeypatch):
    jot("init", "a", "--path", str(tmp_path / "a"), "--remote", str(bare_remote), "--per-author")
    jot("sync", "-d", "a")
    jot("clone", str(bare_remote), "--path", str(tmp_path / "b"), "--name", "b")

    jot("new", "-d", "a", "-m", "alice's day")

    monkeypatch.setenv("JOTLOG_AUTHOR", "bob")
    code, out, err = jot("new", "-d", "b", "-m", "bob's day")   # pulls alice's first
    assert code == 0, err

    monkeypatch.setenv("JOTLOG_AUTHOR", "alice")
    jot("sync", "-d", "a")

    shown = jot("show", "-d", "a")[1]
    assert "alice's day" in shown and "bob's day" in shown


def test_two_people_adding_records_at_once_do_not_conflict(tmp_path, jot, bare_remote, monkeypatch):
    jot("init", "a", "--path", str(tmp_path / "a"), "--layout", "log", "--remote", str(bare_remote))
    jot("sync", "-d", "a")
    jot("clone", str(bare_remote), "--path", str(tmp_path / "b"), "--name", "b")

    jot("new", "Gate repaired", "-d", "a")
    monkeypatch.setenv("JOTLOG_AUTHOR", "bob")
    code, out, err = jot("new", "Rent received", "-d", "b")
    assert code == 0, err

    jot("sync", "-d", "a")

    titles = jot("recent", "-d", "a")[1]
    assert "Gate repaired" in titles and "Rent received" in titles


def test_offline_neither_pulls_nor_pushes(tmp_path, jot, bare_remote):
    jot("init", "a", "--path", str(tmp_path / "a"), "--remote", str(bare_remote))
    jot("sync", "-d", "a")

    code, out, err = jot("new", "-d", "a", "--offline", "-m", "private for now")

    assert code == 0, err
    assert git(bare_remote, "rev-list", "--count", "main") == "1"
    assert "1 to push" in jot("list")[1]

    jot("sync", "-d", "a")

    assert git(bare_remote, "rev-list", "--count", "main") == "2"
    assert "1 to push" not in jot("list")[1]


def test_unreachable_remote_stops_new_unless_offline(tmp_path, jot, make_diary):
    path = make_diary("a")
    git(path, "remote", "add", "origin", str(tmp_path / "does-not-exist.git"))

    code, out, err = jot("new", "-m", "not written")

    assert code == 1
    assert "can't pull recent edits" in err and "can't reach remote" in err
    assert "--offline" in err
    assert not (path / "entries").exists()

    code, out, err = jot("new", "--offline", "-m", "still saved locally")

    assert code == 0, err
    assert "still saved locally" in (path / "entries/2026/03/2026-03-04.md").read_text()
    assert git(path, "log", "-1", "--format=%s") == "Add entry for 2026-03-04"

    # `sync` itself is a real command, so it reports the problem as an error
    assert jot("sync", "-d", "a")[0] == 1


def test_a_rejected_push_keeps_the_commit_and_warns(tmp_path, jot, bare_remote, monkeypatch):
    jot("init", "a", "--path", str(tmp_path / "a"), "--remote", str(bare_remote))
    jot("sync", "-d", "a")

    # make the remote refuse every push
    hook = bare_remote / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\necho 'no pushing today' >&2\nexit 1\n")
    hook.chmod(0o755)

    code, out, err = jot("new", "-d", "a", "-m", "kept")

    assert code == 0
    assert "saved and committed locally" in err
    assert git(tmp_path / "a", "log", "-1", "--format=%s") == "Add entry for 2026-03-04"


def test_sync_can_be_turned_off_per_diary(tmp_path, jot, bare_remote):
    path = tmp_path / "a"
    jot("init", "a", "--path", str(path), "--remote", str(bare_remote))
    (path / ".jotlog/config.toml").write_text(
        'title = "a"\nlayout = "journal"\nformat = 1\nper_author = false\nsync = false\n')

    code, out, err = jot("new", "-d", "a", "-m", "stays local")

    assert code == 0, err
    assert git(bare_remote, "rev-list", "--all", "--count") == "0"
    assert "no remote (or sync is off)" in jot("sync", "-d", "a")[1]


def test_list_shows_the_remote_without_credentials(tmp_path, jot, make_diary):
    path = make_diary("a")
    # a made-up credential, to prove it is never printed
    git(path, "remote", "add", "origin",
        "https://user:s3cret@example.com/me/a.git")  # pragma: allowlist secret

    out = jot("list")[1]

    assert "example.com/me/a.git" in out
    assert "s3cret" not in out
    assert "user:" not in out
