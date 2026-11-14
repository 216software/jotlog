import os
import subprocess
import sys

import pytest

from jotlog import cli


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Every test gets its own home, config, clock, and git identity."""

    home = tmp_path / "home"
    home.mkdir()

    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("JOTLOG_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("JOTLOG_NOW", "2026-03-04T09:30:00")
    monkeypatch.setenv("JOTLOG_AUTHOR", "alice")

    monkeypatch.setenv("GIT_AUTHOR_NAME", "Test Author")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "test@example.com")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "Test Author")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "test@example.com")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")

    for var in ("JOTLOG_DIARY", "VISUAL", "EDITOR", "XDG_CONFIG_HOME"):
        monkeypatch.delenv(var, raising=False)

    monkeypatch.chdir(tmp_path)


@pytest.fixture
def jot(capsys):
    """Run the CLI: jot("new", "-m", "hi") -> (exit code, stdout, stderr)."""

    def run(*argv):
        capsys.readouterr()
        code = cli.main(list(argv))
        out, err = capsys.readouterr()
        return code, out, err

    return run


@pytest.fixture
def make_diary(tmp_path, jot):
    def make(name, *extra):
        path = tmp_path / name
        code, out, err = jot("init", name, "--path", str(path), *extra)
        assert code == 0, err
        return path

    return make


@pytest.fixture
def editor(tmp_path, monkeypatch):
    """A fake $VISUAL that appends $FAKE_EDITOR_TEXT to the file it's given."""

    script = tmp_path / "fake-editor"
    script.write_text(
        "#!{0}\n"
        "import os, sys\n"
        "text = os.environ.get('FAKE_EDITOR_TEXT', '')\n"
        "if text:\n"
        "    with open(sys.argv[-1], 'a') as f:\n"
        "        f.write(text)\n".format(sys.executable))
    script.chmod(0o755)

    monkeypatch.setenv("VISUAL", str(script))

    def set_text(text):
        monkeypatch.setenv("FAKE_EDITOR_TEXT", text)

    return set_text


@pytest.fixture
def bare_remote(tmp_path):
    path = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(path)], check=True)
    return path


def git(path, *args):
    return subprocess.run(
        ["git", *args], cwd=path, capture_output=True, text=True, check=True
    ).stdout.strip()
