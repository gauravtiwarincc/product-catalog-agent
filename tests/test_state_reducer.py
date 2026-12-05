"""Unit tests for AgentState and the add_shortlist_items custom reducer."""

from __future__ import annotations

import pytest

from state.schema import add_shortlist_items, replace_shortlist_signal


def test_add_shortlist_items_appends_and_merges():
    state = None
    state = add_shortlist_items(state, {"id": "P-0001", "name": "Hex Bolt M12", "price": 1.85, "quantity": 2})
    assert len(state) == 1
    assert state[0]["quantity"] == 2

    state = add_shortlist_items(state, {"id": "P-0004", "name": "Hex Nut M12", "price": 0.35, "quantity": 4})
    assert len(state) == 2

    # Adding same id again sums quantities without duplicating rows
    state = add_shortlist_items(state, [{"id": "P-0001", "name": "Hex Bolt M12", "price": 1.85, "quantity": 3}])
    assert len(state) == 2
    assert state[0]["id"] == "P-0001"
    assert state[0]["quantity"] == 5
    assert state[1]["quantity"] == 4


def test_add_shortlist_items_batch_and_replace_signal():
    state = add_shortlist_items(
        [],
        [
            {"id": "P-0001", "quantity": 5},
            {"id": "P-0004", "quantity": 3},
            {"id": "P-0001", "quantity": 2},
        ],
    )
    assert [(i["id"], i["quantity"]) for i in state] == [("P-0001", 7), ("P-0004", 3)]

    # Replace clears and seeds
    state = add_shortlist_items(state, replace_shortlist_signal([{"id": "P-0010", "quantity": 1}]))
    assert [(i["id"], i["quantity"]) for i in state] == [("P-0010", 1)]

    # Replace with empty list clears completely
    state = add_shortlist_items(state, replace_shortlist_signal())
    assert state == []


def test_add_shortlist_items_rejects_invalid_quantity():
    with pytest.raises(ValueError, match="positive"):
        add_shortlist_items([], {"id": "P-0001", "quantity": 0})
    with pytest.raises(ValueError, match="positive"):
        add_shortlist_items([], {"id": "P-0001", "quantity": -2})
