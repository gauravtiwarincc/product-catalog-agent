"""Wrapper around ``catalog.CatalogService`` with defensive checks and compaction."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

from catalog import CatalogService, ProductNotFound

MAX_TOOL_OUTPUT_CHARS = 2000

_DASHES_RE = re.compile(r"[\u2010-\u2015\u2212]+")


def normalize_code(text: str) -> str:
    """Normalize SKU/code strings for consistent matching.

    Handles trailing/leading whitespace, Unicode en/em-dashes (e.g. ``MCB–63A–C``),
    and case differences (e.g. ``sw-2g-13a`` vs ``SW-2G-13A``).
    """
    cleaned = _DASHES_RE.sub("-", text.strip())
    return re.sub(r"\s+", " ", cleaned).lower()


def compact_product_detail(product: Dict[str, Any], max_chars: int = MAX_TOOL_OUTPUT_CHARS) -> Dict[str, Any]:
    """Serialize-safe product detail dict guaranteed to fit within ``max_chars`` JSON.

    Preserves critical transactional and identification fields (``id``, ``code``,
    ``name``, ``category``, ``price``, ``currency``, ``uom``, ``stock``) and trims
    ``description`` first if the serialized row exceeds ``max_chars`` (such as
    ``P-0061`` whose description is 3,635 chars).
    """
    item = {
        "id": product["id"],
        "code": (product.get("code") or "").strip(),
        "name": product.get("name", ""),
        "category": product.get("category", ""),
        "price": product.get("price"),
        "currency": product.get("currency", "MYR"),
        "uom": product.get("uom", ""),
        "stock": product.get("stock"),
        "description": product.get("description", ""),
    }

    if len(json.dumps(item, ensure_ascii=False)) <= max_chars:
        return item

    # Drop verbose description prose progressively until JSON fits under max_chars.
    desc = item["description"]
    item["description_truncated"] = True
    low, high = 0, len(desc)
    best = ""
    while low <= high:
        mid = (low + high) // 2
        candidate_desc = desc[:mid].rstrip() + ("..." if mid < len(desc) else "")
        item["description"] = candidate_desc
        if len(json.dumps(item, ensure_ascii=False)) <= max_chars:
            best = candidate_desc
            low = mid + 1
        else:
            high = mid - 1

    item["description"] = best
    return item


def enforce_char_limit(payload: Any, max_chars: int = MAX_TOOL_OUTPUT_CHARS) -> str:
    """Serialize ``payload`` to JSON and guarantee output length <= ``max_chars``."""
    text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    if len(text) <= max_chars:
        return text
    if isinstance(payload, dict):
        trimmed = dict(payload)
        if "results" in trimmed and isinstance(trimmed["results"], list):
            while len(json.dumps(trimmed, ensure_ascii=False)) > max_chars and trimmed["results"]:
                trimmed["results"] = trimmed["results"][:-1]
            text = json.dumps(trimmed, ensure_ascii=False)
            if len(text) <= max_chars:
                return text
    return text[: max_chars - 3] + "..."


class CatalogClient:
    """Safe facade over the third-party ``CatalogService``.

    Works around verified defects in ``CatalogService`` without modifying
    ``catalog/service.py``:
    - Enforces ``page_mode="strict"`` so out-of-range offsets return ``[]``.
    - Applies ``category`` filtering explicitly because ``CatalogService.search``
      computes ``rows`` by category but discards it before calling ``_index.lookup``.
    - Returns defensive shallow copies so callers cannot mutate catalog cache rows.
    """

    def __init__(self, service: Optional[CatalogService] = None) -> None:
        self._service = service or CatalogService(page_mode="strict")

    @property
    def raw_service(self) -> CatalogService:
        return self._service

    def all_products(self) -> List[Dict[str, Any]]:
        return [dict(row) for row in self._service.all_products()]

    def list_categories(self) -> List[str]:
        return self._service.list_categories()

    def get_product(self, product_id: str) -> Dict[str, Any]:
        return dict(self._service.get_product(product_id))

    def search_keyword(
        self,
        query: str,
        *,
        category: Optional[str] = None,
        limit: int = 10,
        offset: int = 0,
    ) -> List[Dict[str, Any]]:
        """Keyword search with working category filtering."""
        total = len(self._service.all_products())
        hits = self._service.search(query, category=category, limit=total, offset=0)
        if category:
            cat_lower = category.strip().lower()
            hits = [r for r in hits if r.get("category", "").strip().lower() == cat_lower]
        if limit <= 0 or offset < 0:
            return []
        return [dict(r) for r in hits[offset : offset + limit]]

    async def search_keyword_async(
        self,
        query: str,
        *,
        category: Optional[str] = None,
        limit: int = 10,
        offset: int = 0,
    ) -> List[Dict[str, Any]]:
        """Async keyword search calling ``CatalogService.search_async``."""
        total = len(self._service.all_products())
        hits = await self._service.search_async(query, category=category, limit=total, offset=0)
        if category:
            cat_lower = category.strip().lower()
            hits = [r for r in hits if r.get("category", "").strip().lower() == cat_lower]
        if limit <= 0 or offset < 0:
            return []
        return [dict(r) for r in hits[offset : offset + limit]]


__all__ = [
    "CatalogClient",
    "MAX_TOOL_OUTPUT_CHARS",
    "ProductNotFound",
    "compact_product_detail",
    "enforce_char_limit",
    "normalize_code",
]
