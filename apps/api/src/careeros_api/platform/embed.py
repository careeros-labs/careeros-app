"""Meaning vectors ("embeddings") of text, made on our own server by a small open model.

No text leaves the server: the model files are fetched once (`worker_main fetch-model`, also run
when the image is built), pinned to one revision and checked by SHA-256, and after that only read
from disk. Vectors have length 1, so cosine similarity is their dot product.
"""

import hashlib
from collections.abc import Callable, Sequence
from pathlib import Path

import anyio

MODEL = "BAAI/bge-small-en-v1.5"  # MIT licence; this is the name stored with every vector
DIMS = 384
# The model reads about 512 tokens; text past this would be cut by the tokenizer anyway.
MAX_CHARS = 2000

_REPO = "Qdrant/bge-small-en-v1.5-onnx-Q"
_REVISION = "aa8f8b060edb00e03bfdd08813a2949946c8ba55"
_FILE = "model_optimized.onnx"
MODEL_SHA256 = "51f1bd0addd6e859e42c2c8021a5e5461385bb676a649f4b269aa445449f2431"

Embed = Callable[[Sequence[str]], list[list[float]]]


class ModelMissingError(RuntimeError):
    """The model files are not on this machine."""


class ModelChangedError(RuntimeError):
    """The model file on disk is not the pinned one."""


def _snapshot(model_dir: Path) -> Path:
    return model_dir / f"models--{_REPO.replace('/', '--')}" / "snapshots" / _REVISION


def model_file(model_dir: Path) -> Path:
    return _snapshot(model_dir) / _FILE


def ready(model_dir: Path) -> bool:
    """The model files are there (load checks that they are the right ones)."""
    return model_file(model_dir).is_file()


def _check(model_dir: Path) -> None:
    path = model_file(model_dir)
    if not path.is_file():
        raise ModelMissingError(
            f"No embedding model in {model_dir}."
            " Run: python -m careeros_api.worker_main fetch-model"
        )
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != MODEL_SHA256:
            raise ModelChangedError(f"{path} is not the pinned model file.")


def fetch(model_dir: Path) -> None:
    """Downloads the pinned revision (an operator command, never called while serving)."""
    from huggingface_hub import snapshot_download

    snapshot_download(_REPO, revision=_REVISION, cache_dir=model_dir)
    _check(model_dir)


def load(model_dir: Path) -> Embed:
    """The model, read from disk only. Slow (about a second): load once per process."""
    _check(model_dir)
    from fastembed import TextEmbedding
    from loguru import logger

    # fastembed prints its own log lines; ours carry IDs only.
    logger.disable("fastembed")
    model = TextEmbedding(MODEL, specific_model_path=str(_snapshot(model_dir)), lazy_load=False)

    def embed(texts: Sequence[str]) -> list[list[float]]:
        cut = [text[:MAX_CHARS] for text in texts]
        return [vector.tolist() for vector in model.embed(cut, batch_size=32)]

    return embed


def job_text(title: str, company: str | None, text: str) -> str:
    return "\n".join(part for part in (title, company, text) if part)[:MAX_CHARS]


def as_sql(vector: Sequence[float]) -> str:
    """pgvector's text form, passed as a %s parameter and cast with ::vector."""
    return "[" + ",".join(f"{x:.6f}" for x in vector) + "]"


class OnDemand:
    """The API loads the model on the first match sort, once per process; None without the files."""

    def __init__(self, model_dir: Path) -> None:
        self._dir = model_dir
        self._embed: Embed | None = None
        self._lock = anyio.Lock()

    async def get(self) -> Embed | None:
        if self._embed is None:
            async with self._lock:
                if self._embed is None and ready(self._dir):
                    self._embed = await anyio.to_thread.run_sync(load, self._dir)
        return self._embed
