import pytest

from jotlog import config
from jotlog.errors import JotlogError


def test_registry_round_trip(tmp_path):
    config.register("journal", tmp_path / "a")
    config.register("rentals", tmp_path / "b")

    reg = config.load_registry()

    assert reg.diaries == {
        "journal": (tmp_path / "a").resolve(),
        "rentals": (tmp_path / "b").resolve(),
    }


def test_first_diary_becomes_default_and_later_ones_do_not(tmp_path):
    config.register("one", tmp_path / "1")
    config.register("two", tmp_path / "2")

    assert config.load_registry().default == "one"

    config.register("three", tmp_path / "3", make_default=True)

    assert config.load_registry().default == "three"


@pytest.mark.parametrize("bad", ["", "has space", "dots.dots", "a/b", "x" * 65])
def test_invalid_names_are_rejected(tmp_path, bad):
    with pytest.raises(JotlogError):
        config.register(bad, tmp_path / "x")


def test_duplicate_name_or_path_is_rejected(tmp_path):
    config.register("one", tmp_path / "1")

    with pytest.raises(JotlogError, match="already registered"):
        config.register("one", tmp_path / "2")

    with pytest.raises(JotlogError, match="already registered as 'one'"):
        config.register("another", tmp_path / "1")


def test_paths_with_odd_characters_survive(tmp_path):
    weird = tmp_path / 'sp ace "quote" \\ back' / "ünï"
    config.register("weird", weird)

    assert config.load_registry().diaries["weird"] == weird.resolve()


def test_unregister_moves_the_default(tmp_path):
    config.register("one", tmp_path / "1")
    config.register("two", tmp_path / "2")

    path = config.unregister("one")

    assert path == (tmp_path / "1").resolve()
    assert config.load_registry().default == "two"

    # removing the default while exactly one diary remains promotes it
    config.register("three", tmp_path / "3")
    config.unregister("two")

    assert config.load_registry().default == "three"

    # ...but with several left, jotlog won't guess
    config.register("four", tmp_path / "4")
    config.register("five", tmp_path / "5")
    config.unregister("three")

    assert config.load_registry().default is None


def test_unregister_unknown_name_explains(tmp_path):
    config.register("one", tmp_path / "1")

    with pytest.raises(JotlogError, match="Known diaries: one"):
        config.unregister("nope")


def test_corrupt_registry_is_reported_not_crashed():
    config.config_path().parent.mkdir(parents=True)
    config.config_path().write_text("this is [not toml")

    with pytest.raises(JotlogError, match="can't read"):
        config.load_registry()


def make_marked(path):
    (path / ".jotlog").mkdir(parents=True)
    (path / ".jotlog" / "config.toml").write_text('title = "x"\n')
    return path


def test_resolve_prefers_flag_then_env_then_cwd_then_default(tmp_path, monkeypatch):
    a = make_marked(tmp_path / "a")
    b = make_marked(tmp_path / "b")
    c = make_marked(tmp_path / "c")

    config.register("a", a)
    config.register("b", b)
    config.register("c", c, make_default=True)

    # inside b's folder
    inside_b = b / "entries"
    inside_b.mkdir()

    assert config.resolve_diary("a", cwd=inside_b)[0] == "a"

    monkeypatch.setenv("JOTLOG_DIARY", "a")
    assert config.resolve_diary(None, cwd=inside_b)[0] == "a"

    monkeypatch.delenv("JOTLOG_DIARY")
    assert config.resolve_diary(None, cwd=inside_b)[0] == "b"
    assert config.resolve_diary(None, cwd=tmp_path)[0] == "c"


def test_resolve_single_diary_without_default(tmp_path):
    only = make_marked(tmp_path / "only")
    config.register("only", only)
    reg = config.load_registry()
    reg.default = None
    config.save_registry(reg)

    assert config.resolve_diary(None, cwd=tmp_path)[0] == "only"


def test_resolve_errors_are_helpful(tmp_path):
    with pytest.raises(JotlogError, match="jotlog init"):
        config.resolve_diary(None, cwd=tmp_path)

    config.register("a", make_marked(tmp_path / "a"))
    config.register("b", make_marked(tmp_path / "b"))
    reg = config.load_registry()
    reg.default = None
    config.save_registry(reg)

    with pytest.raises(JotlogError, match="several diaries"):
        config.resolve_diary(None, cwd=tmp_path)

    with pytest.raises(JotlogError, match="no diary named 'zzz'"):
        config.resolve_diary("zzz")


def test_a_diary_you_are_inside_works_even_if_unregistered(tmp_path):
    loose = make_marked(tmp_path / "loose")

    name, path = config.resolve_diary(None, cwd=loose)

    assert name == "loose"
    assert path == loose.resolve()
