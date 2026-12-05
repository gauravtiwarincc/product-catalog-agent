"""Verification tests for the third-party CatalogService and catalog data."""

from __future__ import annotations

import json

import pytest

from catalog import CatalogService, ProductNotFound
from services.catalog_client import (
    MAX_TOOL_OUTPUT_CHARS,
    CatalogClient,
    compact_product_detail,
    normalize_code,
)


def test_catalog_service_category_filter_bug():
    """Verify that CatalogService.search() ignores the category parameter."""
    svc = CatalogService(page_mode="strict")
    # Search for "cable" while restricting to "Plumbing" (no cables exist in Plumbing).
    hits = svc.search("cable", category="Plumbing", limit=10)
    # BUG in CatalogService: it computes `rows` filtered by category, logs its count,
    # then calls self._index.lookup(query) over ALL rows and returns non-Plumbing items!
    assert len(hits) > 0
    assert any(h["category"] != "Plumbing" for h in hits)


def test_catalog_client_fixes_category_filter():
    """Verify CatalogClient enforces category filtering properly."""
    client = CatalogClient()
    plumbing_cables = client.search_keyword("cable", category="Plumbing", limit=10)
    assert plumbing_cables == []

    wiring_cables = client.search_keyword("cable", category="Cables & Wiring", limit=10)
    assert len(wiring_cables) > 0
    assert all(r["category"] == "Cables & Wiring" for r in wiring_cables)


def test_catalog_service_legacy_pagination_bug():
    """Verify legacy page_mode clamps out-of-range offsets instead of returning []."""
    strict_svc = CatalogService(page_mode="strict")
    legacy_svc = CatalogService(page_mode="legacy")

    assert strict_svc.search("bolt", limit=2, offset=100) == []
    legacy_hits = legacy_svc.search("bolt", limit=2, offset=100)
    assert len(legacy_hits) > 0  # Legacy repeats the last page


def test_catalog_service_get_product_and_mutability():
    """Verify get_product raises ProductNotFound and returns mutable internal dict."""
    svc = CatalogService()
    with pytest.raises(ProductNotFound):
        svc.get_product("P-9999")

    row = svc.get_product("P-0001")
    assert row["id"] == "P-0001"

    # CatalogClient returns defensive copies
    client = CatalogClient()
    copy_row = client.get_product("P-0001")
    copy_row["name"] = "MUTATED"
    assert client.get_product("P-0001")["name"] != "MUTATED"


@pytest.mark.asyncio
async def test_catalog_service_search_async():
    """Verify search_async behaves consistently with search()."""
    svc = CatalogService(page_mode="strict")
    sync_ids = [r["id"] for r in svc.search("hex bolt", limit=5)]
    async_ids = [r["id"] for r in await svc.search_async("hex bolt", limit=5)]
    assert sync_ids == async_ids


def test_catalog_data_anomalies_and_compaction():
    """Verify real messy catalog anomalies and 2,000-char compaction."""
    client = CatalogClient()
    products = {p["id"]: p for p in client.all_products()}

    assert len(products) == 63
    assert products["P-0053"]["price"] is None
    assert products["0090012"]["price"] is None
    assert products["P-0008"]["stock"] is None
    assert products["P-0028"]["stock"] == 0
    assert products["P-0011"]["code"].endswith(" ")
    assert "\u2013" in products["P-0024"]["code"]
    assert normalize_code(products["P-0024"]["code"]) == "mcb-63a-c"

    raw_p61 = json.dumps(products["P-0061"], ensure_ascii=False)
    assert len(raw_p61) > MAX_TOOL_OUTPUT_CHARS

    compacted = compact_product_detail(products["P-0061"])
    compacted_json = json.dumps(compacted, ensure_ascii=False)
    assert len(compacted_json) <= MAX_TOOL_OUTPUT_CHARS
    assert compacted["id"] == "P-0061"
    assert compacted["price"] == products["P-0061"]["price"]
    assert compacted["stock"] == products["P-0061"]["stock"]
    assert compacted.get("description_truncated") is True
