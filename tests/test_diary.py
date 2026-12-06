import datetime

import pytest

from jotlog.diary import Diary, DiaryConfig, find_diary_root
from jotlog.errors import JotlogError


def test_config_round_trip_with_awkward_text(tmp_path):
    cfg = DiaryConfig(
        title='Rentals: "Unit 2B" \\ café 🏠',
        layout="log",
        per_author=True,
        sync=False,
        remote="upstream",
        branch="trunk",
    )
    cfg.save(tmp_path)

    assert DiaryConfig.load(tmp_path) == cfg


def test_defaults(tmp_path):
    DiaryConfig(title="x").save(tmp_path)
    cfg = DiaryConfig.load(tmp_path)

    assert (cfg.layout, cfg.per_author, cfg.sync, cfg.remote) == ("journal", False, True, None)


def test_unknown_layout_is_rejected(tmp_path):
    with pytest.raises(JotlogError, match="unknown layout"):
        DiaryConfig(title="x", layout="spreadsheet")


def test_missing_config_explains_how_to_adopt(tmp_path):
    with pytest.raises(JotlogError, match="jotlog add"):
        DiaryConfig.load(tmp_path)


def test_newer_format_is_refused(tmp_path):
    (tmp_path / ".jotlog").mkdir()
    (tmp_path / ".jotlog" / "config.toml").write_text('title = "x"\nformat = 99\n')

    with pytest.raises(JotlogError, match="upgrade jotlog"):
        DiaryConfig.load(tmp_path)


def test_find_diary_root_walks_up(tmp_path):
    DiaryConfig(title="x").save(tmp_path / "d")
    deep = tmp_path / "d" / "entries" / "2026"
    deep.mkdir(parents=True)

    assert find_diary_root(deep) == (tmp_path / "d").resolve()
    assert find_diary_root(tmp_path) is None


def test_journal_paths(tmp_path):
    DiaryConfig(title="x", layout="journal").save(tmp_path)
    diary = Diary("x", tmp_path)

    assert diary.journal_path("2026-03-04") == tmp_path / "entries/2026/03/2026-03-04.md"
    assert (diary.journal_path("2026-03-04", "Alice Smith")
            == tmp_path / "entries/2026/03/2026-03-04-alice-smith.md")


def test_record_paths_never_collide(tmp_path):
    DiaryConfig(title="x", layout="log").save(tmp_path)
    diary = Diary("x", tmp_path)
    when = datetime.datetime(2026, 3, 4, 9, 30)

    first = diary.record_path(when, "Fixed the gate")
    first.parent.mkdir(parents=True)
    first.write_text("x")

    second = diary.record_path(when, "Fixed the gate")

    assert first.name == "2026-03-04T0930-fixed-the-gate.md"
    assert second.name == "2026-03-04T0930-fixed-the-gate-2.md"
    assert first.parent == tmp_path / "records/2026/03"


def test_author_comes_from_env_then_git_then_user(tmp_path, monkeypatch):
    DiaryConfig(title="x").save(tmp_path)
    diary = Diary("x", tmp_path)

    assert diary.author() == "alice"

    monkeypatch.delenv("JOTLOG_AUTHOR")
    monkeypatch.setenv("USER", "carol")

    assert diary.author() == "carol"


def test_a_missing_folder_is_reported(tmp_path):
    with pytest.raises(JotlogError, match="missing"):
        Diary("gone", tmp_path / "gone").config


def test_find_diary_root_follows_a_pointer_and_nearest_wins(tmp_path):
    DiaryConfig(title="d").save(tmp_path / "project" / "log")
    (tmp_path / "project" / ".jotlog.toml").write_text('diary = "log"\n')
    (tmp_path / "project" / "src" / "deep").mkdir(parents=True)

    log = (tmp_path / "project" / "log").resolve()

    assert find_diary_root(tmp_path / "project" / "src" / "deep") == log
    assert find_diary_root(tmp_path / "project") == log
    assert find_diary_root(tmp_path / "project" / "log") == log
