"""Interactive async CLI for the Product Catalog Research Agent."""

from __future__ import annotations

import asyncio
import uuid

from agent.graph import build_catalog_agent


async def run_cli() -> None:
    agent = build_catalog_agent()
    thread_id = f"cli-{uuid.uuid4().hex[:8]}"
    config = {"configurable": {"thread_id": thread_id}}

    print("Product Catalog Research Agent (type 'exit' or 'quit' to stop)")
    print("-" * 60)

    while True:
        try:
            user_text = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye!")
            break

        if not user_text:
            continue
        if user_text.lower() in {"exit", "quit"}:
            print("Goodbye!")
            break

        result = await agent.ainvoke(
            {"messages": [{"role": "user", "content": user_text}]},
            config=config,
        )
        ai_msg = result["messages"][-1]
        print(f"\nAgent: {ai_msg.content}")


if __name__ == "__main__":
    asyncio.run(run_cli())
