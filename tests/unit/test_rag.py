from pathlib import Path

from pulseops_ai.rag.chunker import chunk_markdown, load_runbooks
from pulseops_ai.rag.keyword import KeywordRetriever

RUNBOOKS = Path(__file__).resolve().parents[2] / "docs" / "runbooks"


def test_chunking_by_section():
    text = "# Title\n\n## One\nalpha\n\n## Two\nbeta\n"
    chunks = chunk_markdown("rb-x", text)
    assert [c.id for c in chunks] == ["rb-x#1", "rb-x#2"]
    assert chunks[0].text.startswith("Title - One")
    assert "beta" in chunks[1].text


def test_all_runbooks_load_with_four_sections():
    chunks = load_runbooks(RUNBOOKS)
    sources = {c.source for c in chunks}
    assert sources == {
        "rb-error-spike",
        "rb-latency",
        "rb-dependency",
        "rb-resource",
        "rb-bad-deploy",
    }
    assert len(chunks) == 20


def test_keyword_retrieval_finds_the_right_runbook():
    retriever = KeywordRetriever(load_runbooks(RUNBOOKS))
    top = retriever.search("connection refused database connection pool exhausted", k=3)
    assert top[0].source == "rb-dependency"
    top = retriever.search("OOMKilled memory limit restart count", k=3)
    assert top[0].source == "rb-resource"


def test_no_match_returns_empty():
    retriever = KeywordRetriever(load_runbooks(RUNBOOKS))
    assert retriever.search("zzzz qqqq", k=3) == []
