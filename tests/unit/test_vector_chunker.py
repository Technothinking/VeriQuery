import pytest

from analytics_agent.rag.vector import chunker

pytestmark = pytest.mark.week2

NOTE = """---
title: A test note
topic: sql_pitfalls
tags: [null, avg]
applies_to: [orders]
---

# A test note

Intro text before any section.

## First section
Body one.

## Second section
Body two.
"""


def test_parse_splits_by_h2_and_keeps_front_matter():
    chunks = chunker.parse_markdown(NOTE, "analyst_notes/x.md", "analyst_note")
    assert [c.section for c in chunks] == ["Overview", "First section", "Second section"]
    c = chunks[1]
    assert c.section_path == "A test note > First section"
    assert c.metadata["topic"] == "sql_pitfalls"
    assert c.metadata["tags"] == ["null", "avg"]
    assert c.metadata["applies_to"] == ["orders"]
    assert c.metadata["kind"] == "analyst_note"
    assert c.embed_text.startswith("A test note > First section")
    assert "Body one." in c.content and "Body two." not in c.content


def test_crlf_and_missing_front_matter():
    raw = "# Past run\r\n\r\n## Finding\r\nSomething.\r\n"
    chunks = chunker.parse_markdown(raw, "past_analyses/p.md", "past_analysis", "past_analysis")
    assert len(chunks) == 1
    assert chunks[0].metadata["title"] == "Past run"
    assert chunks[0].metadata["topic"] == "past_analysis"
    assert "\r" not in chunks[0].content


def test_long_sections_are_split_on_blank_lines():
    body = "\n\n".join(f"paragraph {i} " + "x" * 200 for i in range(10))
    chunks = chunker.parse_markdown(
        f"# T\n\n## Big\n{body}\n", "s.md", "analyst_note", max_chars=700
    )
    assert len(chunks) > 1
    assert all("(part" in c.section for c in chunks)
    assert all(len(c.content) <= 900 for c in chunks)


def test_real_notes_are_chunked_with_metadata():
    chunks = chunker.discover_chunks()
    sources = {c.source for c in chunks}
    assert len(sources) == 9
    assert all(s.startswith("analyst_notes/") for s in sources)
    assert all(c.content.strip() for c in chunks)
    assert all(c.metadata["topic"] and c.metadata["tags"] for c in chunks)
    dup = [c for c in chunks if c.source.endswith("duplicate_order_items_week.md")]
    assert any("2025-09-08" in c.content for c in dup)


def test_yaml_null_tag_is_kept_as_the_word_null():
    chunks = chunker.discover_chunks()
    nulls = [c for c in chunks if c.source.endswith("null_averaging_trap.md")]
    assert nulls and all("null" in c.metadata["tags"] for c in nulls)
    assert all("None" not in c.metadata["tags"] for c in chunks)
