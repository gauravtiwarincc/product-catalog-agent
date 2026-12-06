"""Agent factory built on ``langchain.agents.create_agent`` (LangChain 1.0.4)."""

from __future__ import annotations

import os
from typing import Any, Optional, Sequence

from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain_core.language_models.chat_models import BaseChatModel
from langgraph.checkpoint.memory import InMemorySaver

from agent.middleware import CatalogModelMiddleware
from agent.prompts import SYSTEM_PROMPT
from services.catalog_client import CatalogClient
from services.hybrid_search import HybridSearchConfig, HybridSearchService
from state.schema import AgentState
from tools.catalog_tools import create_catalog_tools


def resolve_chat_model(model_name: Optional[str] = None) -> BaseChatModel:
    """Instantiate a chat model from environment variables (OpenAI or Anthropic)."""
    load_dotenv()

    if model_name:
        if model_name.startswith("claude"):
            from langchain_anthropic import ChatAnthropic

            return ChatAnthropic(model=model_name, temperature=0)
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(model=model_name, temperature=0)

    env_model = os.getenv("MODEL_NAME")
    base_url = os.getenv("OPENAI_BASE_URL") or os.getenv("OPENAI_API_BASE")
    if os.getenv("OPENAI_API_KEY"):
        from langchain_openai import ChatOpenAI

        kwargs = {"model": env_model or "gpt-4o-mini", "temperature": 0}
        if base_url:
            kwargs["base_url"] = base_url
        return ChatOpenAI(**kwargs)

    if os.getenv("ANTHROPIC_API_KEY"):
        from langchain_anthropic import ChatAnthropic

        return ChatAnthropic(model=env_model or "claude-3-5-haiku-latest", temperature=0)

    raise RuntimeError(
        "No LLM API key found. Set OPENAI_API_KEY or ANTHROPIC_API_KEY in .env "
        "or pass a BaseChatModel instance explicitly to build_catalog_agent(model=...)."
    )


def build_catalog_agent(
    model: Optional[BaseChatModel] = None,
    *,
    model_name: Optional[str] = None,
    search_config: Optional[HybridSearchConfig] = None,
    search_service: Optional[HybridSearchService] = None,
    catalog_client: Optional[CatalogClient] = None,
    middleware: Optional[Sequence[Any]] = None,
    checkpointer: Optional[Any] = None,
):
    """Build the Product Catalog Research Agent using ``langchain.agents.create_agent``."""
    resolved_model = model if model is not None else resolve_chat_model(model_name)
    client = catalog_client or CatalogClient()
    searcher = search_service or HybridSearchService(client=client, config=search_config)
    tools = create_catalog_tools(search_service=searcher, catalog_client=client)
    active_middleware = list(middleware) if middleware is not None else [CatalogModelMiddleware()]
    active_checkpointer = checkpointer if checkpointer is not None else InMemorySaver()

    return create_agent(
        model=resolved_model,
        tools=tools,
        system_prompt=SYSTEM_PROMPT,
        middleware=active_middleware,
        state_schema=AgentState,
        checkpointer=active_checkpointer,
        name="product_catalog_research_agent",
    )
