"""End-to-end tests for the 4 tools, 2000-char limit, middleware, and create_agent graph."""

from __future__ import annotations

import inspect
import json
from typing import Any, List, Optional

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.types import Command

from agent.graph import build_catalog_agent
from agent.middleware import CatalogModelMiddleware
from services.catalog_client import MAX_TOOL_OUTPUT_CHARS, CatalogClient
from tools.catalog_tools import create_catalog_tools


class ScriptedToolCallingModel(BaseChatModel):
    """Deterministic BaseChatModel for testing create_agent without external API keys."""

    responses: List[AIMessage]
    idx: int = 0
    seen_system_prompts: List[str] = []

    @property
    def _llm_type(self) -> str:
        return "scripted-tool-calling"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "ScriptedToolCallingModel":  # noqa: ARG002
        return self

    def _generate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,  # noqa: ARG002
        run_manager: Any = None,  # noqa: ARG002
        **kwargs: Any,  # noqa: ARG002
    ) -> ChatResult:
        if messages and getattr(messages[0], "type", "") == "system":
            self.seen_system_prompts.append(str(messages[0].content))
        msg = self.responses[self.idx]
        self.idx += 1
        return ChatResult(generations=[ChatGeneration(message=msg)])


def test_search_products_is_genuinely_async():
    tools = create_catalog_tools()
    search_tool = tools[0]
    assert search_tool.name == "search_products"
    assert inspect.iscoroutinefunction(search_tool.coroutine)


def test_all_63_product_details_fit_under_2000_chars():
    client = CatalogClient()
    tools = create_catalog_tools(catalog_client=client)
    get_details = tools[1]

    for row in client.all_products():
        res = get_details.invoke(
            {
                "name": "get_product_details",
                "args": {"product_id": row["id"]},
                "id": f"tc-{row['id']}",
                "type": "tool_call",
            }
        )
        assert isinstance(res, Command)
        tool_msg = res.update["messages"][0]
        assert isinstance(tool_msg, ToolMessage)
        assert len(tool_msg.content) <= MAX_TOOL_OUTPUT_CHARS


@pytest.mark.asyncio
async def test_tools_error_handling_and_null_price():
    tools = create_catalog_tools()
    search_tool, details_tool, add_tool, get_shortlist_tool = tools

    # Product not found in get_product_details
    missing = details_tool.invoke(
        {
            "name": "get_product_details",
            "args": {"product_id": "P-9999"},
            "id": "tc-missing",
            "type": "tool_call",
        }
    )
    missing_data = json.loads(missing.content)
    assert missing_data["status"] == "error"
    assert missing_data["error"] == "product_not_found"

    # Invalid quantity in add_to_shortlist
    bad_qty = add_tool.invoke(
        {
            "name": "add_to_shortlist",
            "args": {"product_id": "P-0001", "quantity": -3, "state": {}},
            "id": "tc-badqty",
            "type": "tool_call",
        }
    )
    bad_qty_data = json.loads(bad_qty.content)
    assert bad_qty_data["status"] == "error"
    assert bad_qty_data["error"] == "invalid_quantity"

    # Null-price product (P-0053) + priced product in get_shortlist
    shortlist_state = {
        "shortlist": [
            {"id": "P-0001", "code": "FST-HB-M12X50", "name": "Hex Bolt M12 x 50mm", "price": 1.85, "currency": "MYR", "uom": "PCS", "quantity": 2},
            {"id": "P-0053", "code": "SFT-BOT-S7", "name": "Safety Boots Size 7", "price": None, "currency": "MYR", "uom": "PRS", "quantity": 1},
        ]
    }
    sl_msg = get_shortlist_tool.invoke(
        {
            "name": "get_shortlist",
            "args": {"state": shortlist_state},
            "id": "tc-sl",
            "type": "tool_call",
        }
    )
    sl_data = json.loads(sl_msg.content)
    assert sl_data["status"] == "ok"
    assert sl_data["running_total"] == 3.70
    assert sl_data["unpriced_ids"] == ["P-0053"]

    # Async category-filtered search
    cat_res = await search_tool.ainvoke(
        {
            "name": "search_products",
            "args": {"query": "cable", "category": "Plumbing", "state": {}},
            "id": "tc-cat",
            "type": "tool_call",
        }
    )
    cat_data = json.loads(cat_res.content)
    assert cat_data["status"] == "no_results"


@pytest.mark.asyncio
async def test_create_agent_multiturn_clarification_shortlist_and_middleware():
    middleware = CatalogModelMiddleware()
    model = ScriptedToolCallingModel(
        responses=[
            # Turn 1: Ambiguous search -> needs_clarification
            AIMessage(
                content="",
                tool_calls=[{"name": "search_products", "args": {"query": "hex bolt"}, "id": "call_1", "type": "tool_call"}],
            ),
            AIMessage(content="Please pick one of the matching hex bolts: P-0001, P-0002, P-0003, or P-0009."),
            # Turn 2: User picks P-0002 -> get_product_details
            AIMessage(
                content="",
                tool_calls=[{"name": "get_product_details", "args": {"product_id": "P-0002"}, "id": "call_2", "type": "tool_call"}],
            ),
            AIMessage(content="P-0002 is Hex Bolt M12 x 50mm HD at MYR 2.65 (stock: 180)."),
            # Turn 3: Add 2 of P-0002
            AIMessage(
                content="",
                tool_calls=[{"name": "add_to_shortlist", "args": {"product_id": "P-0002", "quantity": 2}, "id": "call_3", "type": "tool_call"}],
            ),
            AIMessage(content="Added 2 x P-0002 to your shortlist."),
            # Turn 4: Batch add 3 more of P-0002 and 4 of P-0004, then get_shortlist
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "add_to_shortlist",
                        "args": {
                            "items": [
                                {"product_id": "P-0002", "quantity": 3},
                                {"product_id": "P-0004", "quantity": 4},
                            ]
                        },
                        "id": "call_4",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(
                content="",
                tool_calls=[{"name": "get_shortlist", "args": {}, "id": "call_5", "type": "tool_call"}],
            ),
            AIMessage(content="Your shortlist has 5 x P-0002 and 4 x P-0004 for MYR 14.65."),
        ]
    )

    agent = build_catalog_agent(model=model, middleware=[middleware])
    cfg = {"configurable": {"thread_id": "test-thread-1"}}

    r1 = await agent.ainvoke({"messages": [{"role": "user", "content": "Find hex bolt"}]}, config=cfg)
    assert "P-0001" in r1["messages"][-1].content

    r2 = await agent.ainvoke({"messages": [{"role": "user", "content": "Show me P-0002"}]}, config=cfg)
    assert r2["selected_product"]["id"] == "P-0002"

    await agent.ainvoke({"messages": [{"role": "user", "content": "Add 2 of them"}]}, config=cfg)
    r4 = await agent.ainvoke({"messages": [{"role": "user", "content": "Add 3 more P-0002 and 4 of P-0004, then show shortlist"}]}, config=cfg)

    shortlist = r4["shortlist"]
    assert [(i["id"], i["quantity"]) for i in shortlist] == [("P-0002", 5), ("P-0004", 4)]
    assert middleware.call_count == 9
    assert any("[Live Agent State]" in sp for sp in model.seen_system_prompts)
    assert any("P-0002 x2" in sp for sp in model.seen_system_prompts)


@pytest.mark.asyncio
async def test_replace_shortlist_warnings_and_char_limits():
    from services.hybrid_search import HybridSearchService, TfidfSemanticBackend

    tools = create_catalog_tools()
    search_tool, _, add_tool, get_shortlist_tool = tools

    # Search output fits under 2000 chars even for multi-match results
    sr = await search_tool.ainvoke(
        {
            "name": "search_products",
            "args": {"query": "cable", "state": {}},
            "id": "tc-sr-limit",
            "type": "tool_call",
        }
    )
    assert len(sr.content) <= MAX_TOOL_OUTPUT_CHARS

    # Out-of-stock (P-0028) and null-price (P-0053) warnings via add_to_shortlist
    warn_cmd = add_tool.invoke(
        {
            "name": "add_to_shortlist",
            "args": {
                "items": [
                    {"product_id": "P-0028", "quantity": 1},
                    {"product_id": "P-0053", "quantity": 2},
                ],
                "state": {},
            },
            "id": "tc-warn",
            "type": "tool_call",
        }
    )
    assert isinstance(warn_cmd, Command)
    warn_payload = json.loads(warn_cmd.update["messages"][0].content)
    assert warn_payload["status"] == "ok"
    assert len(warn_payload["warnings"]) == 2
    assert len(warn_cmd.update["messages"][0].content) <= MAX_TOOL_OUTPUT_CHARS

    # Replace clears shortlist through the tool
    clear_cmd = add_tool.invoke(
        {
            "name": "add_to_shortlist",
            "args": {"replace": True, "state": {}},
            "id": "tc-clear",
            "type": "tool_call",
        }
    )
    assert isinstance(clear_cmd, Command)
    assert clear_cmd.update["shortlist"] == {"__replace__": True, "items": []}

    # Large shortlist still fits under 2000 chars in get_shortlist
    client = CatalogClient()
    huge_shortlist = [
        {
            "id": p["id"],
            "code": p["code"],
            "name": p["name"],
            "price": p["price"],
            "currency": p["currency"],
            "uom": p["uom"],
            "quantity": 1,
        }
        for p in client.all_products()[:30]
    ]
    sl_res = get_shortlist_tool.invoke(
        {
            "name": "get_shortlist",
            "args": {"state": {"shortlist": huge_shortlist}},
            "id": "tc-huge-sl",
            "type": "tool_call",
        }
    )
    assert len(sl_res.content) <= MAX_TOOL_OUTPUT_CHARS

    # TF-IDF fallback works cleanly
    tfidf_searcher = HybridSearchService(client=client, embedder=TfidfSemanticBackend())
    tfidf_res = await tfidf_searcher.search_async("FST-HB-M12X50")
    assert tfidf_res["status"] == "auto_selected"
    assert tfidf_res["selected"]["product"]["id"] == "P-0001"


@pytest.mark.asyncio
async def test_middleware_handles_model_exception_gracefully():
    class FailingModel(BaseChatModel):
        @property
        def _llm_type(self) -> str:
            return "failing"

        def bind_tools(self, tools: Any, **kwargs: Any) -> "FailingModel":  # noqa: ARG002
            return self

        def _generate(self, messages: List[BaseMessage], **kwargs: Any) -> ChatResult:  # noqa: ARG002
            raise RuntimeError("simulated upstream timeout")

    middleware = CatalogModelMiddleware()
    agent = build_catalog_agent(model=FailingModel(), middleware=[middleware])
    res = await agent.ainvoke(
        {"messages": [{"role": "user", "content": "hello"}]},
        config={"configurable": {"thread_id": "test-fail-mw"}},
    )
    assert "temporary model error" in res["messages"][-1].content
    assert middleware.call_count == 1

