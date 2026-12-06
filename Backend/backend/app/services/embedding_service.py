"""
Embedding Service using a local fastembed model (free, runs on CPU, no API key).

The default model intfloat/multilingual-e5-small handles Bangla and English and
produces 384-dimensional vectors. It is downloaded once (~470MB) on first use and
loaded lazily so the app starts fast.
"""

from functools import lru_cache

from app.core.config import settings

E5_SMALL = "intfloat/multilingual-e5-small"
BATCH_SIZE = 16  # larger batches of long chunks need much more RAM


class EmbeddingsDisabled(RuntimeError):
    pass


def require_enabled() -> None:
    if not settings.ENABLE_EMBEDDINGS:
        raise EmbeddingsDisabled("Document search and AI chat are turned off on this server")


@lru_cache(maxsize=1)
def _model():
    from fastembed import TextEmbedding
    from fastembed.common.model_description import ModelSource, PoolingType

    # fastembed does not list this model itself
    if all(m["model"] != E5_SMALL for m in TextEmbedding.list_supported_models()):
        TextEmbedding.add_custom_model(
            model=E5_SMALL, pooling=PoolingType.MEAN, normalization=True,
            sources=ModelSource(hf=E5_SMALL), dim=384, model_file="onnx/model.onnx",
        )
    return TextEmbedding(settings.EMBEDDING_MODEL)


def _embed(texts: list[str], role: str) -> list[list[float]]:
    require_enabled()  # before anything is downloaded or loaded
    # E5 models are trained to see which side of the search a text is on
    prefix = f"{role}: " if "-e5-" in settings.EMBEDDING_MODEL else ""
    cleaned = [prefix + ((t or "").strip() or " ") for t in texts]
    return [vec.tolist() for vec in _model().embed(cleaned, batch_size=BATCH_SIZE)]


def generate_embeddings(texts: list[str]) -> list[list[float]]:
    """Embed stored texts (chunks, chapters) in one batch."""
    return _embed(texts, "passage") if texts else []


def generate_embedding(query: str) -> list[float]:
    """
    Embed a search query.

    Returns empty list if the query is empty.
    """
    query = (query or "").strip()
    return _embed([query], "query")[0] if query else []
