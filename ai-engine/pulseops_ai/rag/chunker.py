"""Split runbooks (Markdown) into chunks by '## ' section. File name = runbook id."""

from pathlib import Path

from .types import Chunk


def chunk_markdown(source_id: str, text: str) -> list[Chunk]:
    title = source_id
    sections: list[tuple[str, list[str]]] = []
    for line in text.splitlines():
        if line.startswith("# ") and not sections:
            title = line[2:].strip()
        elif line.startswith("## "):
            sections.append((line[3:].strip(), []))
        elif sections:
            sections[-1][1].append(line)
    return [
        Chunk(
            id=f"{source_id}#{i}",
            source=source_id,
            heading=heading,
            text=f"{title} - {heading}\n" + "\n".join(body).strip(),
        )
        for i, (heading, body) in enumerate(sections, start=1)
    ]


def load_runbooks(directory: Path) -> list[Chunk]:
    chunks: list[Chunk] = []
    for path in sorted(directory.glob("*.md")):
        chunks.extend(chunk_markdown(path.stem, path.read_text(encoding="utf-8")))
    return chunks
