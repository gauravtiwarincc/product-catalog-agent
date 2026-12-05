"""Custom middleware wrapping model calls for state context injection and observability."""

from __future__ import annotations

import logging
import time
from typing import Any, Awaitable, Callable, Dict, List

from langchain.agents.middleware import AgentMiddleware, ModelRequest, ModelResponse
from langchain_core.messages import AIMessage

from state.schema import AgentState

logger = logging.getLogger(__name__)


def _format_state_banner(state: Dict[str, Any]) -> str:
    """Summarize current ``selected_product`` and ``shortlist`` for model context."""
    selected = state.get("selected_product")
    shortlist: List[Dict[str, Any]] = state.get("shortlist") or []

    parts: List[str] = ["[Live Agent State]"]
    if selected:
        parts.append(
            f"- Selected product: {selected.get('id')} | {selected.get('code')} | {selected.get('name')}"
        )
    else:
        parts.append("- Selected product: none")

    if shortlist:
        items_desc = ", ".join(
            f"{item.get('id')} x{item.get('quantity', 1)}" for item in shortlist
        )
        parts.append(f"- Shortlist ({len(shortlist)} distinct item(s)): {items_desc}")
    else:
        parts.append("- Shortlist: empty")

    return "\n".join(parts)


class CatalogModelMiddleware(AgentMiddleware[AgentState, Any]):
    """Middleware wrapping sync/async model calls.

    Responsibilities:
    1. Injects a concise live snapshot of ``selected_product`` and ``shortlist``
       from ``AgentState`` into the model system prompt so the model has accurate
       grounding across turns without hallucinating IDs.
    2. Records per-call latency and message counts for observability.
    3. Provides resilient error handling if the underlying model call fails.
    """

    state_schema = AgentState

    def __init__(self, *, inject_state_context: bool = True) -> None:
        super().__init__()
        self.inject_state_context = inject_state_context
        self.call_count: int = 0
        self.last_latency_ms: float = 0.0

    def _prepare_request(self, request: ModelRequest) -> ModelRequest:
        if not self.inject_state_context:
            return request
        banner = _format_state_banner(dict(request.state or {}))
        base_prompt = request.system_prompt or ""
        updated_prompt = f"{base_prompt}\n\n{banner}".strip()
        return request.override(system_prompt=updated_prompt)

    def wrap_model_call(
        self,
        request: ModelRequest,
        handler: Callable[[ModelRequest], ModelResponse],
    ) -> ModelResponse | AIMessage:
        self.call_count += 1
        prepared = self._prepare_request(request)
        t0 = time.perf_counter()
        try:
            response = handler(prepared)
            self.last_latency_ms = (time.perf_counter() - t0) * 1000.0
            logger.info(
                "model_call#%d sync messages=%d latency_ms=%.1f",
                self.call_count,
                len(prepared.messages),
                self.last_latency_ms,
            )
            return response
        except Exception as exc:
            self.last_latency_ms = (time.perf_counter() - t0) * 1000.0
            logger.exception("model_call#%d sync failed: %s", self.call_count, exc)
            return ModelResponse(
                result=[
                    AIMessage(
                        content="I encountered a temporary model error while processing your request. Please try again."
                    )
                ]
            )

    async def awrap_model_call(
        self,
        request: ModelRequest,
        handler: Callable[[ModelRequest], Awaitable[ModelResponse]],
    ) -> ModelResponse | AIMessage:
        self.call_count += 1
        prepared = self._prepare_request(request)
        t0 = time.perf_counter()
        try:
            response = await handler(prepared)
            self.last_latency_ms = (time.perf_counter() - t0) * 1000.0
            logger.info(
                "model_call#%d async messages=%d latency_ms=%.1f",
                self.call_count,
                len(prepared.messages),
                self.last_latency_ms,
            )
            return response
        except Exception as exc:
            self.last_latency_ms = (time.perf_counter() - t0) * 1000.0
            logger.exception("model_call#%d async failed: %s", self.call_count, exc)
            return ModelResponse(
                result=[
                    AIMessage(
                        content="I encountered a temporary model error while processing your request. Please try again."
                    )
                ]
            )
