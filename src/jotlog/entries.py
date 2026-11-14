"""Entry files: markdown text with a small YAML front matter block.

    ---
    date: 2026-03-04
    inserted: '2026-03-04 14:30:00'
    ---

    The text of the entry.

Only the text after the front matter is "the entry".  Everything inside
the front matter is metadata that scripts can query.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

# Entry files start with their date; anything may follow before ".md".
FILENAME_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}).*\.md$")


def split_front_matter(text: str) -> tuple[str, str]:
    """Return (front_matter_text, body).  No front matter means all body."""

    if not text.startswith("---\n"):
        return "", text

    end = text.find("\n---\n", 3)

    if end == -1:
        return "", text

    body = text[end + 5:]

    if body.startswith("\n"):
        body = body[1:]

    return text[4:end + 1], body


def parse_meta(front: str) -> dict:
    """Parse front matter text.  Unparseable front matter counts as empty."""

    if not front.strip():
        return {}

    try:
        data = yaml.safe_load(front)
    except yaml.YAMLError:
        return {}

    return data if isinstance(data, dict) else {}


def render(meta: dict, body: str) -> str:
    """Build the full text of an entry file."""

    front = yaml.safe_dump(
        meta,
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
    )

    return "---\n{0}---\n\n{1}".format(front, body)


def normalize_body(text: str) -> str:
    """Unix line endings and exactly one trailing newline."""

    text = text.replace("\r\n", "\n").replace("\r", "\n")

    if not text.strip():
        return ""

    return text.rstrip("\n") + "\n"


def slugify(text: str, max_len: int = 40, default: str = "record") -> str:
    """Lowercase letters, digits and single dashes, for use in filenames."""

    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:max_len].strip("-")

    return slug or default


@dataclass
class Entry:
    path: Path
    date: str
    meta: dict
    body: str

    @classmethod
    def load(cls, path) -> "Entry":
        path = Path(path)
        text = path.read_text(encoding="utf-8")
        front, body = split_front_matter(text)
        meta = parse_meta(front)
        date = str(meta.get("date") or path.name[:10])[:10]

        return cls(path=path, date=date, meta=meta, body=body)

    @property
    def words(self) -> int:
        return len(self.body.split())

    @property
    def author(self) -> str:
        return str(self.meta.get("author") or "")

    @property
    def kind(self) -> str:
        return str(self.meta.get("type") or "")

    @property
    def title(self) -> str:
        """The title field, or else the first non-blank line of the text."""

        if self.meta.get("title"):
            return str(self.meta["title"])

        for line in self.body.splitlines():
            if line.strip():
                return line.strip()[:70]

        return ""


def entry_files(root: Path) -> list[Path]:
    """All entry files under root, oldest first."""

    if not root.is_dir():
        return []

    files = [
        p for p in root.rglob("*.md")
        if p.is_file() and FILENAME_RE.match(p.name)
    ]

    return sorted(files, key=lambda p: (p.name, str(p)))
