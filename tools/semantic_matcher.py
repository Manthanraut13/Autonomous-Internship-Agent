"""
tools/semantic_matcher.py
-------------------------
Role/mode classification, 384-dim dense embeddings (via worker-only `fastembed`
with deterministic offline fallback), and cosine similarity helpers.
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
from typing import List, Optional, Sequence

logger = logging.getLogger(__name__)

EMBEDDING_DIM = 384
_FASTEMBED_MODEL = None


def _get_fastembed_model():
    """Lazily load `BAAI/bge-small-en-v1.5` in worker environments if installed."""
    global _FASTEMBED_MODEL
    if _FASTEMBED_MODEL is False:
        return None
    if _FASTEMBED_MODEL is not None:
        return _FASTEMBED_MODEL
    try:
        from fastembed import TextEmbedding  # type: ignore

        _FASTEMBED_MODEL = TextEmbedding(model_name="BAAI/bge-small-en-v1.5")
        return _FASTEMBED_MODEL
    except Exception:
        _FASTEMBED_MODEL = False
        return None


def _hash_embedding(text: str, dim: int = EMBEDDING_DIM) -> List[float]:
    """Deterministic lightweight 384-dim unit vector fallback when fastembed is absent."""
    vec = [0.0] * dim
    tokens = re.findall(r"[a-z0-9\+\#\.]{2,}", (text or "").lower())
    if not tokens:
        return vec
    for tok in tokens:
        digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "little") % dim
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0:
        vec = [v / norm for v in vec]
    return vec


def compute_embeddings(texts: List[str]) -> List[List[float]]:
    """Compute 384-dim normalized embeddings for a batch of texts."""
    if not texts:
        return []
    model = _get_fastembed_model()
    if model is not None:
        try:
            return [list(map(float, emb)) for emb in model.embed(texts)]
        except Exception as exc:
            logger.warning("fastembed batch failed, falling back to hash embeddings: %s", exc)
    return [_hash_embedding(t) for t in texts]


def cosine_similarity(vec_a: Optional[Sequence[float]], vec_b: Optional[Sequence[float]]) -> float:
    """Return cosine similarity clamped to [0.0, 1.0]."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(float(a) * float(b) for a, b in zip(vec_a, vec_b))
    na = math.sqrt(sum(float(a) * float(a) for a in vec_a))
    nb = math.sqrt(sum(float(b) * float(b) for b in vec_b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    sim = dot / (na * nb)
    return max(0.0, min(1.0, sim))


def classify_role_type(title: str, description: str = "") -> str:
    """Classify a listing into internship | full-time | part-time | contract."""
    t = (title or "").lower()
    d = (description or "")[:600].lower()
    combined = f"{t} {d}"
    if any(k in t for k in ("intern", "internship", "co-op", "coop", "trainee", "apprentice")):
        return "internship"
    if "part-time" in combined or "part time" in combined:
        return "part-time"
    if "contract" in combined or "freelance" in combined:
        return "contract"
    if "intern" in d[:250]:
        return "internship"
    return "full-time"


def classify_work_mode(location: str = "", description: str = "") -> str:
    """Classify a listing into remote | hybrid | onsite."""
    combined = f"{location or ''} {(description or '')[:400]}".lower()
    if "remote" in combined or "work from home" in combined or "wfh" in combined:
        return "remote"
    if "hybrid" in combined:
        return "hybrid"
    return "onsite"
