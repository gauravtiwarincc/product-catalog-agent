"""State schema and custom reducers for the Product Catalog Research Agent."""

from __future__ import annotations

from typing import Annotated, Any, Dict, List, Optional, TypedDict, Union

from langgraph.graph.message import add_messages


ShortlistUpdate = Optional[Union[List[Dict[str, Any]], Dict[str, Any]]]


def replace_shortlist_signal(items: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Build a replace signal payload for ``add_shortlist_items``.

    Passing this payload as the ``shortlist`` update clears the existing shortlist
    and optionally seeds it with ``items``.
    """
    return {"__replace__": True, "items": list(items or [])}


def _merge_item(merged: Dict[str, Dict[str, Any]], order: List[str], item: Dict[str, Any]) -> None:
    """Merge a single item dict into ``merged`` keyed by ``id``, summing quantities."""
    pid = item.get("id")
    if not pid:
        raise ValueError("Shortlist item must include a non-empty 'id'.")

    qty = int(item.get("quantity", 1))
    if qty <= 0:
        raise ValueError(f"Shortlist item '{pid}' quantity must be positive, got {qty}.")

    if pid in merged:
        updated = dict(merged[pid])
        updated.update({k: v for k, v in item.items() if k != "quantity" and v is not None})
        updated["quantity"] = int(merged[pid].get("quantity", 0)) + qty
        merged[pid] = updated
    else:
        entry = dict(item)
        entry["quantity"] = qty
        merged[pid] = entry
        order.append(pid)


def add_shortlist_items(
    existing: Optional[List[Dict[str, Any]]],
    new: ShortlistUpdate,
) -> List[Dict[str, Any]]:
    """Custom LangGraph reducer for the ``shortlist`` state field.

    Behaviour:
    - Appends new product items (preserving insertion order).
    - Merges items with the same ``id`` by summing their ``quantity``.
    - Supports a replace signal (``{"__replace__": True, "items": [...]}`` or a
      leading ``{"__replace__": True}`` marker inside a list) that clears and
      resets the shortlist.
    """
    if new is None:
        return list(existing or [])

    base_items: List[Dict[str, Any]] = list(existing or [])
    incoming_items: List[Dict[str, Any]] = []

    if isinstance(new, dict):
        if new.get("__replace__") or new.get("action") == "replace":
            base_items = []
            incoming_items = list(new.get("items") or [])
        else:
            incoming_items = [new]
    elif isinstance(new, list):
        for entry in new:
            if isinstance(entry, dict) and (entry.get("__replace__") or entry.get("action") == "replace"):
                base_items = []
                if entry.get("items"):
                    incoming_items.extend(entry["items"])
            else:
                incoming_items.append(entry)
    else:
        raise TypeError(f"Unsupported shortlist update type: {type(new).__name__}")

    merged: Dict[str, Dict[str, Any]] = {}
    order: List[str] = []

    for item in base_items:
        _merge_item(merged, order, item)
    for item in incoming_items:
        _merge_item(merged, order, item)

    return [merged[pid] for pid in order]


class AgentState(TypedDict):
    """State schema for the Product Catalog Research Agent."""

    messages: Annotated[list, add_messages]
    selected_product: Optional[Dict[str, Any]]
    shortlist: Annotated[Optional[List[Dict[str, Any]]], add_shortlist_items]
