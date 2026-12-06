"""Tests for the Web GUI session and HTTP handler."""

from __future__ import annotations

import io
import json
from types import SimpleNamespace

from langchain_core.messages import AIMessage

from agent.web import HTML_PAGE, WebAgentSession, make_handler
from tests.test_tools_and_agent import ScriptedToolCallingModel


class _DummySocket:
    def __init__(self, raw_request: bytes) -> None:
        self._rfile = io.BytesIO(raw_request)
        self._wfile = io.BytesIO()

    def makefile(self, mode: str, *args, **kwargs):  # noqa: ARG002
        return self._rfile if "r" in mode else self._wfile

    def sendall(self, data: bytes) -> None:
        self._wfile.write(data)

    def raw_response(self) -> bytes:
        return self._wfile.getvalue()


def _dispatch(handler_cls, raw_request: bytes) -> tuple[int, dict | str]:
    sock = _DummySocket(raw_request)
    # BaseHTTPRequestHandler handles the request inside __init__
    handler_cls(sock, ("127.0.0.1", 0), SimpleNamespace())
    raw = sock.raw_response().decode("utf-8")
    head, body = raw.split("\r\n\r\n", 1)
    status = int(head.splitlines()[0].split()[1])
    try:
        return status, json.loads(body)
    except json.JSONDecodeError:
        return status, body


def test_web_gui_chat_and_reset():
    model = ScriptedToolCallingModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "search_products",
                        "args": {"query": "FST-HB-M12X50"},
                        "id": "w1",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(content="Auto-selected P-0001."),
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "add_to_shortlist",
                        "args": {"product_id": "P-0001", "quantity": 2},
                        "id": "w2",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(content="Added 2 x P-0001."),
        ]
    )

    session = WebAgentSession(model=model)
    handler_cls = make_handler(session)

    try:
        status, html = _dispatch(handler_cls, b"GET / HTTP/1.1\r\nHost: localhost\r\n\r\n")
        assert status == 200
        assert "CatalogIQ" in html
        assert html == HTML_PAGE

        body1 = json.dumps({"message": "Find FST-HB-M12X50"}).encode("utf-8")
        req1 = (
            f"POST /api/chat HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\n"
            f"Content-Length: {len(body1)}\r\n\r\n"
        ).encode("utf-8") + body1
        st1, r1 = _dispatch(handler_cls, req1)
        assert st1 == 200
        assert r1["selected_product"]["id"] == "P-0001"
        assert r1["tool_traces"][0]["name"] == "search_products"

        body2 = json.dumps({"message": "Add 2"}).encode("utf-8")
        req2 = (
            f"POST /api/chat HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\n"
            f"Content-Length: {len(body2)}\r\n\r\n"
        ).encode("utf-8") + body2
        st2, r2 = _dispatch(handler_cls, req2)
        assert st2 == 200
        assert [(i["id"], i["quantity"]) for i in r2["shortlist"]] == [("P-0001", 2)]

        req_reset = b"POST /api/reset HTTP/1.1\r\nHost: localhost\r\nContent-Length: 0\r\n\r\n"
        st_rst, rr = _dispatch(handler_cls, req_reset)
        assert st_rst == 200
        assert rr["selected_product"] is None
        assert rr["shortlist"] == []
    finally:
        session.close()
