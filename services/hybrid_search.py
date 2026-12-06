"""Hybrid product search combining semantic similarity and keyword/regex matching."""

from __future__ import annotations

import asyncio
import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Protocol, Sequence

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from services.catalog_client import CatalogClient, normalize_code

logger = logging.getLogger(__name__)

_DEFAULT_CACHE_DIR = Path(__file__).resolve().parent.parent / ".model_cache"
_TOKEN_RE = re.compile(r"[a-z0-9.]+")
_COMPACT_RE = re.compile(r"[^a-z0-9]+")
_DECIMAL_UNIT_RE = re.compile(r"\b(\d+)\.0+([a-z]+)\b")


def _compact(text: str) -> str:
    return _COMPACT_RE.sub("", text.lower())


def _expand_unit_tokens(text: str) -> set[str]:
    """Tokenize text while normalizing forms like ``6.0mm`` <-> ``6mm`` and ``wd-40`` <-> ``wd40``."""
    lowered = normalize_code(text)
    raw_tokens = set(_TOKEN_RE.findall(lowered))
    expanded = set(raw_tokens)
    for tok in raw_tokens:
        stripped = _DECIMAL_UNIT_RE.sub(r"\1\2", tok)
        if stripped != tok:
            expanded.add(stripped)
        if "." in tok:
            expanded.add(tok.replace(".0", ""))
    # Also add contiguous alphanumeric chunks split only by whitespace/slashes
    for chunk in re.split(r"[\s/]+", lowered):
        comp = _compact(chunk)
        if len(comp) >= 2:
            expanded.add(comp)
    return expanded


@dataclass(frozen=True)
class HybridSearchConfig:
    """Tunable parameters for the hybrid ranking and confidence decision."""

    w_semantic: float = 0.70
    w_keyword: float = 0.30
    exact_match_bonus: float = 0.35
    dual_match_bonus: float = 0.15
    dual_semantic_floor: float = 0.55
    dual_keyword_floor: float = 0.35
    auto_select_threshold: float = 0.85
    auto_select_margin: float = 0.08
    min_relevance: float = 0.43
    use_catalog_description_hits: bool = False
    square_partial_token_ratio: bool = True


class SemanticEmbedder(Protocol):
    def encode_documents(self, docs: Sequence[str]) -> np.ndarray: ...
    def encode_query(self, query: str) -> np.ndarray: ...


class FastEmbedBackend:
    """Local dense embedding backend using FastEmbed (BAAI/bge-small-en-v1.5)."""

    def __init__(self, model_name: str = "BAAI/bge-small-en-v1.5", cache_dir: Optional[Path] = None) -> None:
        from fastembed import TextEmbedding

        resolved_cache = str(cache_dir or _DEFAULT_CACHE_DIR)
        os.makedirs(resolved_cache, exist_ok=True)
        local_only = not os.environ.get("ALLOW_MODEL_DOWNLOAD", "")
        # Try local cache first if populated; otherwise allow download when permitted.
        try:
            self._model = TextEmbedding(
                model_name=model_name,
                cache_dir=resolved_cache,
                local_files_only=local_only and any(Path(resolved_cache).iterdir()),
            )
        except Exception:
            self._model = TextEmbedding(model_name=model_name, cache_dir=resolved_cache)

    def encode_documents(self, docs: Sequence[str]) -> np.ndarray:
        vecs = np.asarray(list(self._model.embed(list(docs))), dtype=np.float32)
        norms = np.linalg.norm(vecs, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return vecs / norms

    def encode_query(self, query: str) -> np.ndarray:
        vec = np.asarray(list(self._model.embed([query]))[0], dtype=np.float32)
        norm = np.linalg.norm(vec)
        return vec / norm if norm > 0 else vec


class TfidfSemanticBackend:
    """Lightweight offline TF-IDF fallback if dense embeddings are unavailable."""

    def __init__(self) -> None:
        self._vectorizer = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)
        self._doc_matrix = None

    def encode_documents(self, docs: Sequence[str]) -> np.ndarray:
        mat = self._vectorizer.fit_transform(list(docs)).toarray().astype(np.float32)
        norms = np.linalg.norm(mat, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return mat / norms

    def encode_query(self, query: str) -> np.ndarray:
        vec = self._vectorizer.transform([query]).toarray()[0].astype(np.float32)
        norm = np.linalg.norm(vec)
        return vec / norm if norm > 0 else vec


def _build_product_text(row: Dict[str, Any]) -> str:
    name = (row.get("name") or "").strip()
    desc = (row.get("description") or "").strip()
    return f"{name}. {desc}".strip()


def _keyword_score_and_exact(
    query: str,
    row: Dict[str, Any],
    *,
    square_partial_token_ratio: bool = True,
) -> tuple[float, bool]:
    """Compute keyword/regex score over product ``name`` and ``code`` in ``[0, 1]``."""
    q_norm = normalize_code(query)
    if not q_norm:
        return 0.0, False

    id_norm = normalize_code(row.get("id") or "")
    code_norm = normalize_code(row.get("code") or "")
    name_norm = normalize_code(row.get("name") or "")
    q_compact = _compact(q_norm)
    code_compact = _compact(code_norm)
    name_compact = _compact(name_norm)

    # Exact match against normalized id, code, or name
    is_exact = bool(
        (id_norm and q_norm == id_norm)
        or q_norm == code_norm
        or q_norm == name_norm
        or (q_compact and (q_compact == code_compact or q_compact == name_compact))
    )
    if is_exact:
        return 1.0, True

    q_tokens = _expand_unit_tokens(query)
    name_tokens = _expand_unit_tokens(name_norm)
    code_tokens = _expand_unit_tokens(code_norm)
    target_tokens = name_tokens | code_tokens

    if not q_tokens:
        return 0.0, False

    # Token overlap over name + code; squaring dampens incidental 1-word matches
    overlap = len(q_tokens & target_tokens)
    token_ratio = overlap / len(q_tokens)
    if square_partial_token_ratio and overlap < len(q_tokens):
        token_ratio = token_ratio**2

    # Substring / regex presence in name or code
    substring_bonus = 0.0
    if q_norm in code_norm or (len(q_compact) >= 3 and q_compact in code_compact):
        substring_bonus = 0.35
    elif q_norm in name_norm or (len(q_compact) >= 3 and q_compact in name_compact):
        substring_bonus = 0.25
    else:
        # Regex boundary check for compact query tokens inside name/code
        pattern = r"\b" + r".*?\b".join(re.escape(t) for t in sorted(q_tokens)[:4])
        if len(q_tokens) >= 2 and re.search(pattern, f"{name_norm} {code_norm}"):
            substring_bonus = 0.15

    kw_score = min(1.0, 0.70 * token_ratio + substring_bonus)
    return kw_score, False


class HybridSearchService:
    """Combines semantic embeddings and keyword/regex matching into one ranked search."""

    def __init__(
        self,
        client: Optional[CatalogClient] = None,
        config: Optional[HybridSearchConfig] = None,
        embedder: Optional[SemanticEmbedder] = None,
    ) -> None:
        self.client = client or CatalogClient()
        self.config = config or HybridSearchConfig()
        self._products = self.client.all_products()
        self._by_id = {p["id"]: p for p in self._products}

        if embedder is not None:
            self._embedder: SemanticEmbedder = embedder
            self.backend_name = type(embedder).__name__
        else:
            try:
                self._embedder = FastEmbedBackend()
                self.backend_name = "fastembed:BAAI/bge-small-en-v1.5"
            except Exception as exc:
                logger.warning("Falling back to TF-IDF semantic backend: %s", exc)
                self._embedder = TfidfSemanticBackend()
                self.backend_name = "tfidf"

        docs = [_build_product_text(p) for p in self._products]
        self._doc_embeddings = self._embedder.encode_documents(docs)

    def _score_candidates(
        self,
        query: str,
        *,
        category: Optional[str] = None,
        catalog_kw_ids: Optional[set[str]] = None,
    ) -> List[Dict[str, Any]]:
        q_clean = query.strip()
        if not q_clean:
            return []

        q_vec = self._embedder.encode_query(q_clean)
        sem_sims = self._doc_embeddings @ q_vec

        cat_filter = category.strip().lower() if category else None
        cfg = self.config
        catalog_kw_ids = catalog_kw_ids or set()

        scored: List[Dict[str, Any]] = []
        for idx, row in enumerate(self._products):
            if cat_filter and (row.get("category") or "").strip().lower() != cat_filter:
                continue

            sem_score = max(0.0, float(sem_sims[idx]))
            kw_score, is_exact = _keyword_score_and_exact(
                q_clean,
                row,
                square_partial_token_ratio=cfg.square_partial_token_ratio,
            )
            if cfg.use_catalog_description_hits and row["id"] in catalog_kw_ids and kw_score == 0.0:
                kw_score = 0.20

            dual_hit = sem_score >= cfg.dual_semantic_floor and kw_score >= cfg.dual_keyword_floor
            final_score = (
                cfg.w_semantic * sem_score
                + cfg.w_keyword * kw_score
                + (cfg.exact_match_bonus if is_exact else 0.0)
                + (cfg.dual_match_bonus if dual_hit else 0.0)
            )

            if final_score < cfg.min_relevance and not is_exact and kw_score == 0.0:
                continue

            scored.append(
                {
                    "product": dict(row),
                    "score": round(final_score, 4),
                    "confidence": round(min(1.0, final_score), 4),
                    "semantic_score": round(sem_score, 4),
                    "keyword_score": round(kw_score, 4),
                    "exact_match": is_exact,
                    "dual_match": dual_hit,
                }
            )

        scored.sort(key=lambda item: (-item["score"], item["product"]["id"]))
        return scored

    def decide(
        self,
        query: str,
        scored: List[Dict[str, Any]],
        *,
        limit: int = 5,
    ) -> Dict[str, Any]:
        """Classify ranked matches into auto_selected, needs_clarification, or no_results."""
        if not scored:
            return {
                "status": "no_results",
                "query": query,
                "results": [],
                "categories": self.client.list_categories(),
                "message": (
                    f"No products matched '{query}'. Try broader terms, a product code, "
                    "or browse one of the available categories."
                ),
            }

        top1 = scored[0]
        top2 = scored[1] if len(scored) > 1 else None
        margin = (top1["score"] - top2["score"]) if top2 else top1["score"]
        cfg = self.config

        multiple_exact = sum(1 for item in scored[:limit] if item["exact_match"]) > 1
        clear_margin = top2 is None or margin >= cfg.auto_select_margin
        high_confidence = (
            not multiple_exact
            and clear_margin
            and (top1["exact_match"] or top1["score"] >= cfg.auto_select_threshold)
        )

        if high_confidence:
            return {
                "status": "auto_selected",
                "query": query,
                "selected": top1,
                "results": scored[:limit],
                "message": (
                    f"Auto-selected {top1['product']['id']} ({top1['product']['name']}) "
                    f"with confidence {top1['confidence']:.2f}."
                ),
            }

        top_choices = scored[:limit]
        noun = "match" if len(top_choices) == 1 else "matches"
        return {
            "status": "needs_clarification",
            "query": query,
            "results": top_choices,
            "question": (
                f"I found {len(top_choices)} possible {noun} for '{query}'. "
                "Which product would you like to inspect?"
            ),
        }

    def search(
        self,
        query: str,
        *,
        category: Optional[str] = None,
        limit: int = 5,
    ) -> Dict[str, Any]:
        """Synchronous hybrid search."""
        kw_hits = self.client.search_keyword(query, category=category, limit=len(self._products))
        kw_ids = {r["id"] for r in kw_hits}
        scored = self._score_candidates(query, category=category, catalog_kw_ids=kw_ids)
        return self.decide(query, scored, limit=limit)

    async def search_async(
        self,
        query: str,
        *,
        category: Optional[str] = None,
        limit: int = 5,
    ) -> Dict[str, Any]:
        """Genuinely async hybrid search backed by ``CatalogClient.search_keyword_async``."""
        kw_hits = await self.client.search_keyword_async(
            query, category=category, limit=len(self._products)
        )
        kw_ids = {r["id"] for r in kw_hits}
        scored = await asyncio.to_thread(
            self._score_candidates,
            query,
            category=category,
            catalog_kw_ids=kw_ids,
        )
        return self.decide(query, scored, limit=limit)
