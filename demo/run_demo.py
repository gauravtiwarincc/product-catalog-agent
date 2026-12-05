"""Generate the three required demo transcripts by running the real create_agent graph.

By default (or when no LLM API key is configured), runs with a deterministic
tool-calling chat model driving the real LangGraph ``create_agent`` graph,
``CatalogModelMiddleware``, ``AgentState`` custom reducer, and all 4 real tools.
Pass ``--live`` when ``OPENAI_API_KEY`` or ``ANTHROPIC_API_KEY`` is configured in
``.env`` to run against a live LLM.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from agent.graph import build_catalog_agent, resolve_chat_model
from agent.middleware import CatalogModelMiddleware
from services.catalog_client import CatalogClient
from services.hybrid_search import HybridSearchService

TRANSCRIPT_DIR = Path(__file__).resolve().parent / "transcripts"


class DemoToolCallingModel(BaseChatModel):
    """Deterministic BaseChatModel that formats real tool outputs for reproducible demos."""

    planned_calls: List[Optional[List[Dict[str, Any]]]]
    step_idx: int = 0

    @property
    def _llm_type(self) -> str:
        return "demo-tool-calling-model"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "DemoToolCallingModel":  # noqa: ARG002
        return self

    def _summarize_tool_messages(self, tool_msgs: List[ToolMessage]) -> str:
        sections: List[str] = []
        for tm in tool_msgs:
            try:
                data = json.loads(tm.content)
            except Exception:
                sections.append(str(tm.content))
                continue

            status = data.get("status")
            if status == "needs_clarification":
                lines = [data.get("question", "Please choose one of the options below:")]
                for idx, item in enumerate(data.get("results", []), start=1):
                    price_str = f"{item['currency']} {item['price']:.2f}" if item.get("price") is not None else "Price TBD"
                    lines.append(
                        f"{idx}. **{item['id']}** (`{item['code']}`) — {item['name']} | {price_str} | Stock: {item.get('stock')}"
                    )
                sections.append("\n".join(lines))
            elif status == "auto_selected":
                p = data["selected_product"]
                sections.append(
                    f"Found exact/high-confidence match **{p['id']}** (`{p['code']}` — {p['name']}). Selected it for you."
                )
            elif status == "ok" and "product" in data:
                p = data["product"]
                price_str = f"{p['currency']} {p['price']:.2f}" if p.get("price") is not None else "Price TBD"
                sections.append(
                    f"**{p['id']} — {p['name']}** (`{p['code']}`)\n"
                    f"- Category: {p['category']}\n"
                    f"- Price: {price_str} per {p['uom']}\n"
                    f"- Stock: {p.get('stock')}\n"
                    f"- Description: {p.get('description')}"
                )
            elif status == "ok" and "added" in data:
                added_str = ", ".join(f"{a['quantity']} x {a['id']} ({a['name']})" for a in data["added"])
                msg = f"Updated shortlist ({data.get('action')}): {added_str}."
                if data.get("warnings"):
                    msg += "\nNotes: " + "; ".join(data["warnings"])
                sections.append(msg)
            elif status == "ok" and "items" in data:
                lines = ["Current shortlist:"]
                for item in data["items"]:
                    lt = f"{data['currency']} {item['line_total']:.2f}" if item.get("line_total") is not None else "Price TBD"
                    lines.append(f"- {item['id']} ({item['name']}): qty {item['quantity']} -> {lt}")
                lines.append(f"**Running total:** {data['currency']} {data['running_total']:.2f} ({data['total_units']} total units)")
                sections.append("\n".join(lines))
            elif status == "no_results":
                cats = ", ".join(data.get("categories", []))
                sections.append(f"{data.get('message')} Available categories: {cats}.")
            elif status == "error":
                sections.append(f"Error ({data.get('error')}): {data.get('message')}")
            else:
                sections.append(json.dumps(data, indent=2))
        return "\n\n".join(sections)

    def _generate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,  # noqa: ARG002
        run_manager: Any = None,  # noqa: ARG002
        **kwargs: Any,  # noqa: ARG002
    ) -> ChatResult:
        # Collect consecutive trailing ToolMessages since the last AIMessage
        trailing_tools: List[ToolMessage] = []
        for msg in reversed(messages):
            if isinstance(msg, ToolMessage):
                trailing_tools.append(msg)
            else:
                break
        trailing_tools.reverse()

        if trailing_tools:
            # Look ahead: if next planned entry is a follow-up tool call after a tool (e.g. get_shortlist), emit it
            if self.step_idx < len(self.planned_calls) and self.planned_calls[self.step_idx] is not None:
                calls = self.planned_calls[self.step_idx]
                self.step_idx += 1
                return ChatResult(generations=[ChatGeneration(message=AIMessage(content="", tool_calls=calls))])
            if self.step_idx < len(self.planned_calls):
                self.step_idx += 1
            return ChatResult(generations=[ChatGeneration(message=AIMessage(content=self._summarize_tool_messages(trailing_tools)))])

        calls = self.planned_calls[self.step_idx] if self.step_idx < len(self.planned_calls) else None
        self.step_idx += 1
        if calls:
            return ChatResult(generations=[ChatGeneration(message=AIMessage(content="", tool_calls=calls))])
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content="How can I help with the catalog?"))])


async def _run_scenario(
    filename: str,
    title: str,
    turns: List[str],
    planned_calls: List[Optional[List[Dict[str, Any]]]],
    *,
    live: bool,
    shared_searcher: HybridSearchService,
    shared_client: CatalogClient,
) -> Path:
    middleware = CatalogModelMiddleware()
    if live:
        model = resolve_chat_model()
        mode_note = f"Live LLM ({type(model).__name__})"
    else:
        model = DemoToolCallingModel(planned_calls=planned_calls)
        mode_note = "Deterministic DemoToolCallingModel driving real LangGraph create_agent + tools + reducer"

    agent = build_catalog_agent(
        model=model,
        search_service=shared_searcher,
        catalog_client=shared_client,
        middleware=[middleware],
    )
    config = {"configurable": {"thread_id": f"demo-{filename}"}}

    lines: List[str] = [
        f"# {title}",
        "",
        f"> Mode: `{mode_note}` | LangChain `create_agent` + `CatalogModelMiddleware`",
        "",
    ]

    msg_cursor = 0
    final_state: Dict[str, Any] = {}
    for turn_idx, user_text in enumerate(turns, start=1):
        lines.append(f"## Turn {turn_idx}")
        lines.append(f"**User:** {user_text}")
        lines.append("")

        final_state = await agent.ainvoke(
            {"messages": [{"role": "user", "content": user_text}]},
            config=config,
        )
        new_msgs = final_state["messages"][msg_cursor:]
        msg_cursor = len(final_state["messages"])

        for m in new_msgs:
            if isinstance(m, HumanMessage):
                continue
            if isinstance(m, AIMessage) and m.tool_calls:
                for tc in m.tool_calls:
                    lines.append(f"**Tool Call:** `{tc['name']}({json.dumps(tc['args'])})`")
            elif isinstance(m, ToolMessage):
                lines.append(f"**Tool Result ({m.name}):**")
                lines.append("```json")
                lines.append(m.content)
                lines.append("```")
            elif isinstance(m, AIMessage) and m.content:
                lines.append("")
                lines.append(f"**Agent:**\n{m.content}")
                lines.append("")

    lines.extend(
        [
            "---",
            "## Final Agent State Snapshot",
            f"- `middleware.call_count`: `{middleware.call_count}`",
            f"- `selected_product`: `{(final_state.get('selected_product') or {}).get('id')}`",
            f"- `shortlist`: `{json.dumps(final_state.get('shortlist') or [], ensure_ascii=False)}`",
            "",
        ]
    )

    TRANSCRIPT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = TRANSCRIPT_DIR / filename
    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path


async def main(live: bool = False) -> None:
    client = CatalogClient()
    searcher = HybridSearchService(client=client)

    # 1. Ambiguous search -> clarification -> selection
    p1 = await _run_scenario(
        "01_ambiguous_search_clarification.md",
        "Demo 1: Ambiguous Search -> Clarification -> Selection",
        turns=[
            "I need a hex bolt",
            "Let's inspect P-0002",
        ],
        planned_calls=[
            [{"name": "search_products", "args": {"query": "hex bolt"}, "id": "d1_c1", "type": "tool_call"}],
            None,
            [{"name": "get_product_details", "args": {"product_id": "P-0002"}, "id": "d1_c2", "type": "tool_call"}],
            None,
        ],
        live=live,
        shared_searcher=searcher,
        shared_client=client,
    )

    # 2. State across turns: add items over several messages, batch add, then view shortlist merged
    p2 = await _run_scenario(
        "02_state_across_turns_shortlist.md",
        "Demo 2: Multi-Turn State & Shortlist Merging (with Batch Add)",
        turns=[
            "Find FST-HB-M12X50",
            "Add 2 of them to my shortlist",
            "Add 3 more of P-0001 and 4 of P-0004, then show my shortlist",
        ],
        planned_calls=[
            [{"name": "search_products", "args": {"query": "FST-HB-M12X50"}, "id": "d2_c1", "type": "tool_call"}],
            None,
            [{"name": "add_to_shortlist", "args": {"product_id": "P-0001", "quantity": 2}, "id": "d2_c2", "type": "tool_call"}],
            None,
            [
                {
                    "name": "add_to_shortlist",
                    "args": {
                        "items": [
                            {"product_id": "P-0001", "quantity": 3},
                            {"product_id": "P-0004", "quantity": 4},
                        ]
                    },
                    "id": "d2_c3",
                    "type": "tool_call",
                }
            ],
            [{"name": "get_shortlist", "args": {}, "id": "d2_c4", "type": "tool_call"}],
            None,
        ],
        live=live,
        shared_searcher=searcher,
        shared_client=client,
    )

    # 3. Error cases handled gracefully (ProductNotFound, invalid quantity, no_results)
    p3 = await _run_scenario(
        "03_error_cases_handled.md",
        "Demo 3: Graceful Error Handling",
        turns=[
            "Show details for P-9999",
            "Add -3 of P-0001 to my shortlist",
            "Search for quantum flux capacitor",
        ],
        planned_calls=[
            [{"name": "get_product_details", "args": {"product_id": "P-9999"}, "id": "d3_c1", "type": "tool_call"}],
            None,
            [{"name": "add_to_shortlist", "args": {"product_id": "P-0001", "quantity": -3}, "id": "d3_c2", "type": "tool_call"}],
            None,
            [{"name": "search_products", "args": {"query": "quantum flux capacitor"}, "id": "d3_c3", "type": "tool_call"}],
            None,
        ],
        live=live,
        shared_searcher=searcher,
        shared_client=client,
    )

    print("Generated transcripts:")
    for path in (p1, p2, p3):
        print(f" - {path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="Use live LLM configured in .env")
    args = parser.parse_args()
    asyncio.run(main(live=args.live))
