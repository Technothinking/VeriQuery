"""Markdown chunker for the vector index (Week 2, Day 5).

One chunk per `##` section. Front matter (title, topic, tags, applies_to) is copied into every
chunk's metadata so retrieval can filter on it. Sections longer than MAX_CHARS are split on
blank lines. Files without front matter (future past_analyses) are handled too.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from analytics_agent.core.config import PROJECT_ROOT

KNOWLEDGE_DIR = PROJECT_ROOT / "data" / "knowledge"
NOTES_DIR = KNOWLEDGE_DIR / "analyst_notes"
PAST_DIR = KNOWLEDGE_DIR / "past_analyses"

NOTE_PREFIX = "analyst_notes/"
PAST_PREFIX = "past_analyses/"
MAX_CHARS = 1800

FRONT = re.compile(r"\A---\n(.*?)\n---\n", re.S)


@dataclass
class Chunk:
    source: str  # e.g. "analyst_notes/null_averaging_trap.md"
    section_path: str  # "Title > Section"
    section: str
    content: str
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def embed_text(self) -> str:
        """Text sent to the embedding model: the heading context plus the body."""
        return f"{self.section_path}\n\n{self.content}"


def _label(value: Any) -> str:
    """Front-matter list items as written. YAML 1.1 turns bare null/yes/no/on/off into None/bool."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _split_long(text: str, max_chars: int) -> list[str]:
    if len(text) <= max_chars:
        return [text]
    parts: list[str] = []
    cur = ""
    for para in text.split("\n\n"):
        if cur and len(cur) + len(para) + 2 > max_chars:
            parts.append(cur.strip())
            cur = ""
        cur = f"{cur}\n\n{para}" if cur else para
    if cur.strip():
        parts.append(cur.strip())
    return parts


def parse_markdown(
    text: str, source: str, kind: str, default_topic: str | None = None, max_chars: int = MAX_CHARS
) -> list[Chunk]:
    text = text.replace("\r\n", "\n")
    meta: dict[str, Any] = {}
    match = FRONT.match(text)
    if match:
        meta = yaml.safe_load(match.group(1)) or {}
        body = text[match.end() :]
    else:
        body = text

    title = meta.get("title")
    sections: list[tuple[str, list[str]]] = [("Overview", [])]
    for line in body.split("\n"):
        if line.startswith("# ") and not title:
            title = line[2:].strip()
            continue
        if line.startswith("# "):
            continue
        if line.startswith("## "):
            sections.append((line[3:].strip(), []))
            continue
        sections[-1][1].append(line)
    title = title or Path(source).stem.replace("_", " ")

    base = {
        "kind": kind,
        "title": title,
        "topic": meta.get("topic") or default_topic,
        "tags": [_label(t) for t in (meta.get("tags") or [])],
        "applies_to": [_label(a) for a in (meta.get("applies_to") or [])],
    }
    chunks: list[Chunk] = []
    for name, lines in sections:
        content = "\n".join(lines).strip()
        if not content:
            continue
        pieces = _split_long(content, max_chars)
        for j, piece in enumerate(pieces, 1):
            section = name if len(pieces) == 1 else f"{name} (part {j})"
            chunks.append(
                Chunk(
                    source=source,
                    section_path=f"{title} > {section}",
                    section=section,
                    content=piece,
                    metadata={**base, "section": section},
                )
            )
    return chunks


def discover_chunks(
    notes_dir: Path = NOTES_DIR, past_dir: Path = PAST_DIR, max_chars: int = MAX_CHARS
) -> list[Chunk]:
    chunks: list[Chunk] = []
    for path in sorted(notes_dir.glob("*.md")):
        chunks += parse_markdown(
            path.read_text(encoding="utf-8"),
            f"{NOTE_PREFIX}{path.name}",
            "analyst_note",
            max_chars=max_chars,
        )
    if past_dir.exists():
        for path in sorted(past_dir.glob("*.md")):
            chunks += parse_markdown(
                path.read_text(encoding="utf-8"),
                f"{PAST_PREFIX}{path.name}",
                "past_analysis",
                default_topic="past_analysis",
                max_chars=max_chars,
            )
    return chunks
