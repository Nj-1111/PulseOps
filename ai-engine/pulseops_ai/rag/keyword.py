"""Dependency-free retriever (IDF-weighted keyword overlap). Used in tests and as a fallback."""

import math
import re
from collections import Counter
from dataclasses import replace

from .types import Chunk

_TOKEN = re.compile(r"[a-z0-9]{3,}")


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


class KeywordRetriever:
    def __init__(self, chunks: list[Chunk]):
        self._chunks = chunks
        self._tf = [Counter(_tokens(c.text)) for c in chunks]
        df: Counter[str] = Counter()
        for tf in self._tf:
            df.update(tf.keys())
        n = max(len(chunks), 1)
        self._idf = {t: math.log(1 + n / d) for t, d in df.items()}

    def search(self, query: str, k: int = 3) -> list[Chunk]:
        q = set(_tokens(query))
        scored = []
        for chunk, tf in zip(self._chunks, self._tf, strict=True):
            length = max(sum(tf.values()), 1)
            score = sum(self._idf[t] * (1 + math.log(tf[t])) for t in q if t in tf)
            if score > 0:
                scored.append(replace(chunk, score=score / math.sqrt(length)))
        return sorted(scored, key=lambda c: c.score, reverse=True)[:k]
