"""Local embeddings (free, no API). 384 dimensions - must match the pgvector column."""

EMBEDDING_DIM = 384


class FastEmbedder:
    def __init__(self, model: str = "BAAI/bge-small-en-v1.5"):
        self._model_name = model
        self._model = None

    def embed(self, texts: list[str]) -> list[list[float]]:
        if self._model is None:
            from fastembed import TextEmbedding  # downloads the model on first use (~130 MB)

            self._model = TextEmbedding(model_name=self._model_name)
        return [[float(x) for x in vec] for vec in self._model.embed(texts)]
