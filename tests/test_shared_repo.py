"""A diary kept as a folder inside a bigger repository, such as a project's code."""

import subprocess

import pytest
from conftest import git


@pytest.fixture
def project(tmp_path, bare_remote):
    """A code repository with one pushed commit, and a clone of it elsewhere."""

    path = tmp_path / "project"
    subprocess.run(["git", "clone", "-q", str(bare_remote), str(path)], check=True,
                   capture_output=True)
    (path / "code.py").write_text("print('hello')\n")
    git(path, "add", "code.py")
    git(path, "commit", "-q", "-m", "Add code")
    git(path, "push", "-q", "-u", "origin", "main")
    return path


@pytest.fixture
def other_clone(tmp_path, bare_remote, project):
    path = tmp_path / "other"
    subprocess.run(["git", "clone", "-q", str(bare_remote), str(path)], check=True,
                   capture_output=True)
    return path


@pytest.fixture
def devlog(project, jot):
    code, out, err = jot("init", "devlog", "--path", str(project / "log"))
    assert code == 0, err
    return project / "log"


def remote_log(bare_remote):
    return git(bare_remote, "log", "--format=%s", "main").splitlines()


def test_init_uses_the_surrounding_repository(project, devlog, jot):
    assert not (devlog / ".git").exists()
    assert git(project, "log", "-1", "--format=%s") == "Start the diary"
    assert git(project, "show", "--name-only", "--format=", "HEAD").splitlines() == [
        ".jotlog.toml", "log/.gitignore", "log/.jotlog/config.toml", "log/README.md"]
    assert (project / ".jotlog.toml").read_text().endswith('diary = "log"\n')


def test_init_inside_a_repository_refuses_a_remote(project, jot, bare_remote):
    code, out, err = jot("init", "devlog", "--path", str(project / "log"),
                         "--remote", str(bare_remote))

    assert code == 1
    assert "leave out --remote" in err
    assert not (project / "log").exists()


def test_new_commits_only_the_entry_and_pushes_it(project, devlog, jot, bare_remote):
    (project / "code.py").write_text("print('half done')\n")
    git(project, "add", "code.py")                 # staged, not jotlog's to commit

    code, out, err = jot("new", "-d", "devlog", "-m", "worked on the parser")

    assert code == 0, err
    assert git(project, "show", "--name-only", "--format=", "HEAD") == \
        "log/entries/2026/03/2026-03-04.md"
    assert git(project, "diff", "--cached", "--name-only") == "code.py"
    # Uncommitted code is no obstacle when the remote has nothing new.
    assert err == ""
    assert remote_log(bare_remote)[0] == "Add entry for 2026-03-04"


def test_new_stops_when_uncommitted_code_prevents_the_pull(
        project, devlog, other_clone, jot):
    jot("sync", "-d", "devlog")
    git(other_clone, "pull", "-q")
    (other_clone / "other.py").write_text("x = 1\n")
    git(other_clone, "add", "other.py")
    git(other_clone, "commit", "-q", "-m", "Someone else's change")
    git(other_clone, "push", "-q")
    (project / "code.py").write_text("print('half done')\n")
    head = git(project, "rev-parse", "HEAD")

    code, out, err = jot("new", "-d", "devlog", "-m", "not written")

    assert code == 1
    assert "can't pull recent edits" in err and "uncommitted changes" in err
    assert not (devlog / "entries").exists()
    assert git(project, "rev-parse", "HEAD") == head


def test_unpushed_code_commits_hold_back_the_push(project, devlog, jot, bare_remote):
    jot("sync", "-d", "devlog")
    (project / "code.py").write_text("print('not ready')\n")
    git(project, "commit", "-q", "-am", "Work in progress")

    code, out, err = jot("new", "-d", "devlog", "-m", "note")

    assert code == 0, err
    assert "saved and committed locally" in err and "unpushed commits" in err
    assert "Work in progress" not in remote_log(bare_remote)
    assert git(project, "log", "-1", "--format=%s") == "Add entry for 2026-03-04"

    # `jotlog sync` is an explicit request, so it reports this as an error.
    assert jot("sync", "-d", "devlog")[0] == 1

    git(project, "push", "-q")                     # the entry goes with the code
    assert remote_log(bare_remote)[0] == "Add entry for 2026-03-04"


def test_pull_only_fast_forwards(project, devlog, other_clone, jot, bare_remote):
    jot("sync", "-d", "devlog")
    git(other_clone, "pull", "-q")
    (other_clone / "other.py").write_text("x = 1\n")
    git(other_clone, "add", "other.py")
    git(other_clone, "commit", "-q", "-m", "Someone else's change")
    git(other_clone, "push", "-q")

    # Nothing local yet: a plain fast-forward brings their change in.
    assert jot("new", "-d", "devlog", "-m", "first")[0] == 0
    assert (project / "other.py").exists()

    # Now both sides move on; jotlog must not rebase local code commits.
    git(other_clone, "pull", "-q")
    (other_clone / "other.py").write_text("x = 2\n")
    git(other_clone, "commit", "-q", "-am", "Another change")
    git(other_clone, "push", "-q")
    (project / "code.py").write_text("print('mine')\n")
    git(project, "commit", "-q", "-am", "My change")
    mine = git(project, "rev-parse", "HEAD")

    code, out, err = jot("new", "-d", "devlog", "-m", "second")

    assert code == 1
    assert "couldn't fast-forward" in err
    assert git(project, "rev-parse", "HEAD") == mine


def test_entries_follow_an_unpushed_branch(project, devlog, jot, bare_remote):
    jot("sync", "-d", "devlog")
    git(project, "switch", "-q", "-c", "feature")
    (project / "code.py").write_text("print('wip')\n")   # nothing to pull, so no error

    code, out, err = jot("new", "-d", "devlog", "-m", "on a branch")

    assert code == 0, err
    assert "no branch 'feature'" in err
    assert git(project, "log", "-1", "--format=%s", "feature") == "Add entry for 2026-03-04"
    assert "Add entry for 2026-03-04" not in remote_log(bare_remote)


def test_list_ignores_changes_outside_the_diary(project, devlog, jot):
    jot("sync", "-d", "devlog")
    (project / "code.py").write_text("print('edited')\n")
    (project / "notes.txt").write_text("untracked\n")

    out = jot("list")[1]

    assert "clean" in out
    assert "remote.git" in out


def test_a_diary_without_git_still_works(tmp_path, jot):
    path = tmp_path / "plain"
    path.mkdir()
    assert jot("add", str(path), "--name", "plain")[0] == 0

    code, out, err = jot("new", "-d", "plain", "-m", "no git at all")

    assert code == 0, err
    assert "no git at all" in (path / "entries/2026/03/2026-03-04.md").read_text()
    assert "no git" in jot("list")[1]
    assert "Nothing to sync" in jot("sync", "-d", "plain")[1]


# --------------------------------------------------------------------
# the project's .jotlog.toml pointer

@pytest.fixture
def personal(tmp_path, jot):
    """Another diary, made the default, to prove the pointer beats it."""

    code, out, err = jot("init", "personal", "--path", str(tmp_path / "personal"),
                         "--default")
    assert code == 0, err
    return tmp_path / "personal"


def test_new_from_a_sibling_folder_uses_the_projects_diary(
        project, devlog, personal, jot, monkeypatch):
    (project / "src").mkdir()
    monkeypatch.chdir(project / "src")

    code, out, err = jot("new", "--offline", "-m", "from src")

    assert code == 0, err
    assert (devlog / "entries/2026/03/2026-03-04.md").exists()
    assert not (personal / "entries").exists()


def test_the_pointer_works_without_registering(project, devlog, personal, jot, monkeypatch):
    jot("remove", "devlog")
    monkeypatch.chdir(project)

    code, out, err = jot("new", "--offline", "-m", "unregistered")

    assert code == 0, err
    assert "unregistered" in (devlog / "entries/2026/03/2026-03-04.md").read_text()


def test_a_broken_pointer_is_an_error_not_the_default(project, devlog, personal, jot,
                                                      monkeypatch):
    (project / ".jotlog.toml").write_text('diary = "moved-away"\n')
    monkeypatch.chdir(project)

    code, out, err = jot("new", "--offline", "-m", "where does this go?")

    assert code == 1
    assert "isn't a diary" in err
    assert not (personal / "entries").exists()


def test_the_pointer_must_be_relative(project, devlog, jot, monkeypatch):
    (project / ".jotlog.toml").write_text('diary = "{0}"\n'.format(devlog))
    monkeypatch.chdir(project)

    code, out, err = jot("new", "--offline", "-m", "x")

    assert code == 1
    assert "relative" in err


def test_init_leaves_an_existing_pointer_alone(project, devlog, jot):
    before = (project / ".jotlog.toml").read_text()

    code, out, err = jot("init", "second", "--path", str(project / "notes" / "second"))

    assert code == 0, err
    assert "left alone" in out
    assert (project / ".jotlog.toml").read_text() == before


def test_init_from_a_subfolder_points_from_the_top(project, jot, monkeypatch):
    (project / "src").mkdir()
    monkeypatch.chdir(project / "src")

    assert jot("init", "devlog", "--path", "../log")[0] == 0

    assert (project / ".jotlog.toml").read_text().endswith('diary = "log"\n')
    assert (project / "log/.jotlog/config.toml").is_file()
