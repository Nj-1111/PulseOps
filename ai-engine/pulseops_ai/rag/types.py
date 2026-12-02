from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Chunk:
    id: str  # e.g. "rb-error-spike#2" - this is what the model cites
    source: str  # runbook id, e.g. "rb-error-spike"
    heading: str
    text: str
    score: float = 0.0


class Retriever(Protocol):
    def search(self, query: str, k: int = 3) -> list[Chunk]: ...
