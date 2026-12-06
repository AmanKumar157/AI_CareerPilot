"""Semantic Vector Embeddings and Cosine Similarity Engine.

Uses Hugging Face `sentence-transformers/all-MiniLM-L6-v2` (384-dim dense
sentence embeddings) as the primary embedding backend, with a deterministic
local feature-hashing fallback when sentence-transformers is unavailable.
"""

import asyncio
import logging
import re
import sys
import threading
from typing import Any, List, Optional
import numpy as np
from backend.core.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

EMBEDDING_MODEL_NAME = settings.embedding_model_name
VECTOR_DIM = 384

_model_lock = threading.Lock()
_minilm_model: Optional[Any] = None
_minilm_load_failed = False


def _ensure_kernels_safe() -> None:
    """Disable optional `kernels` Rust extension if blocked by OS DLL policy."""
    if "kernels" in sys.modules:
        return
    try:
        import kernels  # noqa: F401
    except Exception:
        sys.modules["kernels"] = None


def _get_minilm_model() -> Optional[Any]:
    """Lazily load and cache the sentence-transformers/all-MiniLM-L6-v2 model."""
    global _minilm_model, _minilm_load_failed
    if _minilm_model is not None:
        return _minilm_model
    if _minilm_load_failed:
        return None

    with _model_lock:
        if _minilm_model is not None:
            return _minilm_model
        if _minilm_load_failed:
            return None

        try:
            _ensure_kernels_safe()
            from sentence_transformers import SentenceTransformer

            try:
                _minilm_model = SentenceTransformer(
                    EMBEDDING_MODEL_NAME,
                    local_files_only=True,
                    model_kwargs={"use_kernels": False},
                )
            except Exception:
                _minilm_model = SentenceTransformer(
                    EMBEDDING_MODEL_NAME,
                    model_kwargs={"use_kernels": False},
                )
            return _minilm_model
        except Exception as exc:
            _minilm_load_failed = True
            logger.warning("Failed to load %s; using local hash fallback: %s", EMBEDDING_MODEL_NAME, exc)
            return None


def is_minilm_active() -> bool:
    """Return True if sentence-transformers/all-MiniLM-L6-v2 is loaded and active."""
    return _get_minilm_model() is not None


def get_active_embedding_model_name() -> str:
    """Return the active embedding backend identifier."""
    return EMBEDDING_MODEL_NAME if is_minilm_active() else "local-hash-fallback"


def _tokenize(text: str) -> List[str]:
    """Tokenize and normalize text into clean words and bi-grams."""
    clean = re.sub(r"[^\w\s]", " ", text.lower())
    words = [w for w in clean.split() if len(w) > 1]
    bigrams = [f"{words[i]}_{words[i+1]}" for i in range(len(words) - 1)]
    return words + bigrams


def generate_local_embedding(text: str, dim: int = VECTOR_DIM) -> List[float]:
    """Generates a deterministic unit-normalized semantic vector using feature hashing."""
    tokens = _tokenize(text)
    if not tokens:
        return [0.0] * dim

    vec = np.zeros(dim, dtype=np.float32)

    for token in tokens:
        h1 = hash(token) % dim
        h2 = hash(token + "_salt") % dim

        weight = 1.0
        if any(char.isupper() for char in token) or "_" in token:
            weight = 1.5

        vec[h1] += weight
        vec[h2] += weight * 0.5

    norm = np.linalg.norm(vec)
    if norm > 0:
        vec = vec / norm

    return vec.tolist()


def _chunk_text_for_minilm(text: str, chunk_words: int = 180, step_words: int = 140, max_chunks: int = 4) -> List[str]:
    """Split long documents into overlapping windows suited for all-MiniLM-L6-v2's 256-token window."""
    words = text.split()
    if len(words) <= chunk_words:
        return [text] if text.strip() else []

    chunks: List[str] = []
    for start in range(0, len(words), step_words):
        chunk = " ".join(words[start : start + chunk_words]).strip()
        if chunk:
            chunks.append(chunk)
        if len(chunks) >= max_chunks:
            break
    return chunks


def generate_minilm_embeddings(texts: List[str]) -> List[List[float]]:
    """Generate 384-dim L2-normalized embeddings for a batch of texts using all-MiniLM-L6-v2."""
    if not texts:
        return []

    model = _get_minilm_model()
    if model is None:
        return [generate_local_embedding(t) for t in texts]

    # Map each text to one or more overlapping chunks, encode in one batch, then mean-pool per text
    all_chunks: List[str] = []
    chunk_spans: List[tuple[int, int]] = []
    for text in texts:
        chunks = _chunk_text_for_minilm(text)
        start_idx = len(all_chunks)
        if not chunks:
            chunk_spans.append((start_idx, start_idx))
        else:
            all_chunks.extend(chunks)
            chunk_spans.append((start_idx, len(all_chunks)))

    if not all_chunks:
        return [[0.0] * VECTOR_DIM for _ in texts]

    encoded = model.encode(all_chunks, normalize_embeddings=True, show_progress_bar=False)
    encoded_np = np.asarray(encoded, dtype=np.float32)

    results: List[List[float]] = []
    for start_idx, end_idx in chunk_spans:
        if start_idx == end_idx:
            results.append([0.0] * VECTOR_DIM)
            continue
        if end_idx - start_idx == 1:
            vec = encoded_np[start_idx]
        else:
            vec = np.mean(encoded_np[start_idx:end_idx], axis=0)
            norm = np.linalg.norm(vec)
            if norm > 0:
                vec = vec / norm
        results.append(vec.tolist())

    return results


def generate_minilm_embedding(text: str) -> List[float]:
    """Generate a single 384-dim L2-normalized embedding using all-MiniLM-L6-v2."""
    if not text or not text.strip():
        return [0.0] * VECTOR_DIM
    return generate_minilm_embeddings([text])[0]


async def get_embedding(text: str) -> List[float]:
    """Return 384-dim embedding for input text using sentence-transformers/all-MiniLM-L6-v2."""
    return await asyncio.to_thread(generate_minilm_embedding, text)


async def get_embeddings(texts: List[str]) -> List[List[float]]:
    """Batch-encode multiple texts using sentence-transformers/all-MiniLM-L6-v2."""
    return await asyncio.to_thread(generate_minilm_embeddings, texts)


def cosine_similarity(v1: List[float], v2: List[float]) -> float:
    """Computes cosine similarity between two vectors, strictly bounded in [0.0, 1.0]."""
    a = np.array(v1, dtype=np.float32)
    b = np.array(v2, dtype=np.float32)

    norm_a = np.linalg.norm(a)
    norm_b = np.linalg.norm(b)

    if norm_a == 0 or norm_b == 0:
        return 0.0

    sim = float(np.dot(a, b) / (norm_a * norm_b))
    return max(0.0, min(1.0, (sim + 1.0) / 2.0 if sim < 0 else sim))


def raw_cosine_similarity(v1: List[float], v2: List[float]) -> float:
    """Computes signed cosine similarity in [-1.0, 1.0] for prototype classification."""
    a = np.array(v1, dtype=np.float32)
    b = np.array(v2, dtype=np.float32)

    norm_a = np.linalg.norm(a)
    norm_b = np.linalg.norm(b)

    if norm_a == 0 or norm_b == 0:
        return 0.0

    return float(np.dot(a, b) / (norm_a * norm_b))
