"""LangChain tools for searching, inspecting, and shortlisting catalog products."""

from __future__ import annotations

import json
from typing import Annotated, Any, Dict, List, Optional

from langchain.tools import InjectedToolCallId, tool
from langchain_core.messages import ToolMessage
from langgraph.prebuilt import InjectedState
from langgraph.types import Command
from pydantic import BaseModel, Field

from services.catalog_client import (
    MAX_TOOL_OUTPUT_CHARS,
    CatalogClient,
    ProductNotFound,
    compact_product_detail,
    enforce_char_limit,
)
from services.hybrid_search import HybridSearchService
from state.schema import replace_shortlist_signal


class ShortlistBatchEntry(BaseModel):
    """Single item in a batch shortlist request."""

    product_id: str = Field(description="Catalog product ID (e.g., 'P-0001').")
    quantity: int = Field(default=1, description="Positive integer quantity to add.")


def _compact_search_hit(hit: Dict[str, Any]) -> Dict[str, Any]:
    """Strip verbose description from search results to stay well within 2,000 chars."""
    p = hit["product"]
    return {
        "id": p["id"],
        "code": (p.get("code") or "").strip(),
        "name": p.get("name", ""),
        "category": p.get("category", ""),
        "price": p.get("price"),
        "currency": p.get("currency", "MYR"),
        "uom": p.get("uom", ""),
        "stock": p.get("stock"),
        "score": hit["score"],
        "confidence": hit["confidence"],
    }


def _fit_dict_under_limit(payload: Dict[str, Any], max_chars: int = MAX_TOOL_OUTPUT_CHARS) -> Dict[str, Any]:
    """Trim list fields progressively so ``json.dumps(payload)`` is <= ``max_chars``."""
    if len(json.dumps(payload, ensure_ascii=False)) <= max_chars:
        return payload
    trimmed = dict(payload)
    for list_key in ("results", "items", "categories"):
        if list_key in trimmed and isinstance(trimmed[list_key], list):
            items = list(trimmed[list_key])
            while items and len(json.dumps(trimmed, ensure_ascii=False)) > max_chars:
                items.pop()
                trimmed[list_key] = items
            trimmed["truncated"] = True
    return trimmed


def create_catalog_tools(
    search_service: Optional[HybridSearchService] = None,
    catalog_client: Optional[CatalogClient] = None,
) -> List[Any]:
    """Instantiate the four catalog tools bound to shared service instances."""
    client = catalog_client or CatalogClient()
    searcher = search_service or HybridSearchService(client=client)

    @tool
    async def search_products(
        query: str,
        category: Optional[str] = None,
        state: Annotated[Dict[str, Any], InjectedState] = None,  # noqa: ARG001
        tool_call_id: Annotated[str, InjectedToolCallId] = "",
    ) -> Dict[str, Any] | Command:
        """Search the product catalog using hybrid semantic + keyword ranking.

        Returns one auto-selected high-confidence match (updating ``selected_product``),
        up to 5 ambiguous matches with ``status: "needs_clarification"``, or a friendly
        ``no_results`` suggestion.
        """
        if not query or not query.strip():
            return {
                "status": "error",
                "error": "empty_query",
                "message": "Please provide a product name, code, or description to search.",
            }

        outcome = await searcher.search_async(query, category=category, limit=5)
        status = outcome["status"]

        if status == "auto_selected":
            selected_row = outcome["selected"]["product"]
            compacted_selected = compact_product_detail(selected_row)
            payload = _fit_dict_under_limit(
                {
                    "status": "auto_selected",
                    "query": query,
                    "selected_product": compacted_selected,
                    "score": outcome["selected"]["score"],
                    "confidence": outcome["selected"]["confidence"],
                    "message": outcome["message"],
                }
            )
            return Command(
                update={
                    "selected_product": compacted_selected,
                    "messages": [
                        ToolMessage(
                            content=enforce_char_limit(payload),
                            tool_call_id=tool_call_id,
                        )
                    ],
                }
            )

        if status == "needs_clarification":
            choices = [_compact_search_hit(h) for h in outcome["results"]]
            payload = _fit_dict_under_limit(
                {
                    "status": "needs_clarification",
                    "query": query,
                    "question": outcome["question"],
                    "results": choices,
                }
            )
            return payload

        payload = _fit_dict_under_limit(
            {
                "status": "no_results",
                "query": query,
                "message": outcome["message"],
                "categories": outcome.get("categories", []),
            }
        )
        return payload

    @tool
    def get_product_details(
        product_id: str,
        tool_call_id: Annotated[str, InjectedToolCallId] = "",
    ) -> Dict[str, Any] | Command:
        """Fetch full price, stock, and description details for a single product ID."""
        pid = (product_id or "").strip()
        if not pid:
            return {
                "status": "error",
                "error": "invalid_product_id",
                "message": "Product ID must not be empty.",
            }

        try:
            row = client.get_product(pid)
        except ProductNotFound:
            return {
                "status": "error",
                "error": "product_not_found",
                "product_id": pid,
                "message": f"Product '{pid}' was not found in the catalog. Try searching by name or SKU first.",
            }

        compacted = compact_product_detail(row)
        payload = _fit_dict_under_limit(
            {
                "status": "ok",
                "product": compacted,
            }
        )
        return Command(
            update={
                "selected_product": compacted,
                "messages": [
                    ToolMessage(
                        content=enforce_char_limit(payload),
                        tool_call_id=tool_call_id,
                    )
                ],
            }
        )

    @tool
    def add_to_shortlist(
        product_id: Optional[str] = None,
        quantity: int = 1,
        items: Optional[List[ShortlistBatchEntry]] = None,
        replace: bool = False,
        state: Annotated[Dict[str, Any], InjectedState] = None,  # noqa: ARG001
        tool_call_id: Annotated[str, InjectedToolCallId] = "",
    ) -> Dict[str, Any] | Command:
        """Add one or more products to the shortlist via the custom state reducer.

        Supports single-item addition (``product_id``, ``quantity``), batch additions
        via ``items``, and clearing/replacing the shortlist when ``replace=True``.
        """
        requests: List[Dict[str, Any]] = []
        if items:
            for entry in items:
                if isinstance(entry, ShortlistBatchEntry):
                    requests.append({"product_id": entry.product_id, "quantity": entry.quantity})
                elif isinstance(entry, dict):
                    requests.append(entry)
        elif product_id is not None:
            requests.append({"product_id": product_id, "quantity": quantity})
        elif replace:
            payload = {"status": "ok", "action": "cleared", "message": "Shortlist cleared."}
            return Command(
                update={
                    "shortlist": replace_shortlist_signal([]),
                    "messages": [
                        ToolMessage(
                            content=enforce_char_limit(payload),
                            tool_call_id=tool_call_id,
                        )
                    ],
                }
            )
        else:
            return {
                "status": "error",
                "error": "missing_items",
                "message": "Provide product_id and quantity, or items, or replace=True to clear.",
            }

        entries_to_add: List[Dict[str, Any]] = []
        warnings: List[str] = []

        for req in requests:
            pid = str(req.get("product_id", "")).strip()
            raw_qty = req.get("quantity", 1)

            if isinstance(raw_qty, bool) or not isinstance(raw_qty, int) or raw_qty <= 0:
                return {
                    "status": "error",
                    "error": "invalid_quantity",
                    "product_id": pid,
                    "quantity": raw_qty,
                    "message": f"Invalid quantity '{raw_qty}' for '{pid}'. Quantity must be a positive whole number.",
                }

            if not pid:
                return {
                    "status": "error",
                    "error": "invalid_product_id",
                    "message": "Product ID must not be empty.",
                }

            try:
                product = client.get_product(pid)
            except ProductNotFound:
                return {
                    "status": "error",
                    "error": "product_not_found",
                    "product_id": pid,
                    "message": f"Cannot add '{pid}': product not found in catalog.",
                }

            stock = product.get("stock")
            if stock == 0:
                warnings.append(f"{pid} currently has 0 stock (out of stock).")
            elif stock is None:
                warnings.append(f"{pid} stock count is unrecorded.")
            elif raw_qty > stock:
                warnings.append(f"Requested {raw_qty} of {pid}, but only {stock} in stock.")

            if product.get("price") is None:
                warnings.append(f"{pid} has no listed price yet (price pending).")

            entries_to_add.append(
                {
                    "id": product["id"],
                    "code": (product.get("code") or "").strip(),
                    "name": product.get("name", ""),
                    "price": product.get("price"),
                    "currency": product.get("currency", "MYR"),
                    "uom": product.get("uom", ""),
                    "stock": stock,
                    "quantity": raw_qty,
                }
            )

        update_value = (
            replace_shortlist_signal(entries_to_add) if replace else entries_to_add
        )
        payload = _fit_dict_under_limit(
            {
                "status": "ok",
                "action": "replaced" if replace else "added",
                "added": [
                    {"id": e["id"], "name": e["name"], "quantity": e["quantity"]}
                    for e in entries_to_add
                ],
                "warnings": warnings,
            }
        )
        return Command(
            update={
                "shortlist": update_value,
                "messages": [
                    ToolMessage(
                        content=enforce_char_limit(payload),
                        tool_call_id=tool_call_id,
                    )
                ],
            }
        )

    @tool
    def get_shortlist(
        state: Annotated[Dict[str, Any], InjectedState] = None,
    ) -> Dict[str, Any]:
        """Return the current shortlist and running total read directly from agent state."""
        shortlist: List[Dict[str, Any]] = list((state or {}).get("shortlist") or [])
        if not shortlist:
            return {
                "status": "empty",
                "items": [],
                "item_count": 0,
                "total_units": 0,
                "running_total": 0.0,
                "currency": "MYR",
                "message": "Your shortlist is currently empty.",
            }

        lines: List[Dict[str, Any]] = []
        running_total = 0.0
        total_units = 0
        unpriced_ids: List[str] = []
        currency = "MYR"

        for item in shortlist:
            qty = int(item.get("quantity", 1))
            price = item.get("price")
            currency = item.get("currency") or currency
            total_units += qty
            if price is not None:
                line_total = round(float(price) * qty, 2)
                running_total = round(running_total + line_total, 2)
            else:
                line_total = None
                unpriced_ids.append(item["id"])

            lines.append(
                {
                    "id": item["id"],
                    "code": item.get("code", ""),
                    "name": item.get("name", ""),
                    "quantity": qty,
                    "unit_price": price,
                    "line_total": line_total,
                    "uom": item.get("uom", ""),
                }
            )

        payload: Dict[str, Any] = {
            "status": "ok",
            "items": lines,
            "item_count": len(lines),
            "total_units": total_units,
            "running_total": running_total,
            "currency": currency,
        }
        if unpriced_ids:
            payload["unpriced_ids"] = unpriced_ids
            payload["note"] = (
                f"Items with null price ({', '.join(unpriced_ids)}) are excluded from running_total."
            )
        return _fit_dict_under_limit(payload)

    return [search_products, get_product_details, add_to_shortlist, get_shortlist]
