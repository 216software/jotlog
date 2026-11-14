import datetime

from jotlog import entries

# An entry in the shape the original, personal version of this tool
# wrote.  New versions must keep reading it.
LEGACY = """\
---
date: 2026-03-04
inserted: "2026-03-04 14:30:00"
---

Wed Mar 04, 2026 09:30 AM


Planted the tomatoes.
"""


def test_split_front_matter():
    front, body = entries.split_front_matter(LEGACY)

    assert front == 'date: 2026-03-04\ninserted: "2026-03-04 14:30:00"\n'
    assert body.startswith("Wed Mar 04")


def test_no_front_matter_means_all_body():
    assert entries.split_front_matter("just text\n") == ("", "just text\n")
    assert entries.split_front_matter("---\nnever closed\n") == ("", "---\nnever closed\n")


def test_empty_front_matter():
    front, body = entries.split_front_matter("---\n---\n\nhello\n")

    assert front == ""
    assert body == "hello\n"


def test_render_round_trips():
    meta = {
        "date": datetime.date(2026, 3, 4),
        "title": "Fixed the: gate",
        "tags": ["repair", "garden"],
        "amount": 120,
        "inserted": "2026-03-04 14:30:00",
    }

    text = entries.render(meta, "Body here.\n")
    front, body = entries.split_front_matter(text)

    assert body == "Body here.\n"
    assert entries.parse_meta(front) == meta
    assert "date: 2026-03-04\n" in text


def test_entry_load_reads_legacy_files(tmp_path):
    path = tmp_path / "2026-03-04.md"
    path.write_text(LEGACY)

    entry = entries.Entry.load(path)

    assert entry.date == "2026-03-04"
    assert entry.words == 9
    assert entry.title == "Wed Mar 04, 2026 09:30 AM"
    assert entry.author == ""


def test_entry_without_front_matter_gets_date_from_filename(tmp_path):
    path = tmp_path / "2026-05-06-notes.md"
    path.write_text("plain text\n")

    entry = entries.Entry.load(path)

    assert entry.date == "2026-05-06"
    assert entry.meta == {}


def test_broken_front_matter_does_not_crash(tmp_path):
    path = tmp_path / "2026-05-06.md"
    path.write_text("---\nkey: [unclosed\n---\n\nstill readable\n")

    entry = entries.Entry.load(path)

    assert entry.meta == {}
    assert entry.body == "still readable\n"


def test_title_prefers_the_field_over_the_first_line(tmp_path):
    path = tmp_path / "2026-05-06.md"
    path.write_text("---\ntitle: Real title\n---\n\nfirst line\n")

    assert entries.Entry.load(path).title == "Real title"


def test_normalize_body():
    assert entries.normalize_body("a\r\nb\r\n\r\n\r\n") == "a\nb\n"
    assert entries.normalize_body("   \n\n") == ""
    assert entries.normalize_body("no newline") == "no newline\n"


def test_slugify():
    assert entries.slugify("Fixed the gate!") == "fixed-the-gate"
    assert entries.slugify("  ***  ") == "record"
    assert entries.slugify("ÄÖÜ", default="x") == "x"
    assert len(entries.slugify("word " * 50)) <= 40
    assert not entries.slugify("word " * 50).endswith("-")


def test_entry_files_only_match_dated_markdown_and_sort_by_date(tmp_path):
    for name in ("2026/03/2026-03-05.md", "2025/12/2025-12-31-bob.md",
                 "2026/03/2026-03-04.md", "2026/03/README.md", "2026/03/2026-03-04.txt"):
        f = tmp_path / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("x")

    names = [p.name for p in entries.entry_files(tmp_path)]

    assert names == ["2025-12-31-bob.md", "2026-03-04.md", "2026-03-05.md"]


def test_entry_files_of_a_missing_folder_is_empty(tmp_path):
    assert entries.entry_files(tmp_path / "nope") == []
