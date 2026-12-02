"""pgvector storage and retrieval using plain SQL (no extra Python package needed)."""

from dataclasses import dataclass
from typing import Protocol

from sqlalchemy import Engine, text

from .types import Chunk


class Embedder(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]: ...


def _vec(values: list[float]) -> str:
    return "[" + ",".join(f"{v:.6f}" for v in values) + "]"


def ingest_chunks(engine: Engine, chunks: list[Chunk], embedder: Embedder) -> int:
    vectors = embedder.embed([c.text for c in chunks])
    with engine.begin() as conn:
        for chunk, vector in zip(chunks, vectors, strict=True):
            conn.execute(
                text(
                    """
                    INSERT INTO document_chunks (chunk_id, source, heading, content, embedding)
                    VALUES (:chunk_id, :source, :heading, :content, CAST(:emb AS vector))
                    ON CONFLICT (chunk_id) DO UPDATE SET
                        source = EXCLUDED.source, heading = EXCLUDED.heading,
                        content = EXCLUDED.content, embedding = EXCLUDED.embedding
                    """
                ),
                {
                    "chunk_id": chunk.id,
                    "source": chunk.source,
                    "heading": chunk.heading,
                    "content": chunk.text,
                    "emb": _vec(vector),
                },
            )
    return len(chunks)


@dataclass
class PgVectorRetriever:
    engine: Engine
    embedder: Embedder

    def search(self, query: str, k: int = 3) -> list[Chunk]:
        q = _vec(self.embedder.embed([query])[0])
        with self.engine.connect() as conn:
            rows = conn.execute(
                text(
                    """
                    SELECT chunk_id, source, heading, content,
                           1 - (embedding <=> CAST(:q AS vector)) AS score
                    FROM document_chunks
                    ORDER BY embedding <=> CAST(:q AS vector)
                    LIMIT :k
                    """
                ),
                {"q": q, "k": k},
            ).all()
        return [Chunk(r.chunk_id, r.source, r.heading, r.content, float(r.score)) for r in rows]
