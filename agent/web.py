"""Zero-dependency local Web GUI for testing and recording demos of the Catalog Agent."""

from __future__ import annotations

import argparse
import asyncio
import json
import threading
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from agent.graph import build_catalog_agent
from agent.middleware import CatalogModelMiddleware

HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>CatalogIQ — Product Catalog Research Agent</title>
  <style>
    :root {
      --bg: #0f172a;
      --panel: #1e293b;
      --panel-2: #162032;
      --border: #334155;
      --text: #f1f5f9;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --accent-2: #818cf8;
      --green: #34d399;
      --amber: #fbbf24;
      --red: #f87171;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      height: 100vh;
      display: flex;
      flex-direction: column;
    }
    header {
      padding: 12px 20px;
      background: var(--panel);
      border-bottom: 1px solid var(--border);
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
    }
    .brand {
      display: flex;
      align-items: center;
      gap: 10px;
      font-weight: 700;
      font-size: 16px;
    }
    .badge {
      font-size: 11px;
      padding: 3px 8px;
      border-radius: 999px;
      background: rgba(56, 189, 248, 0.15);
      color: var(--accent);
      border: 1px solid rgba(56, 189, 248, 0.35);
      font-weight: 600;
    }
    .header-actions {
      display: flex;
      align-items: center;
      gap: 10px;
    }
    .btn-secondary {
      background: var(--panel-2);
      color: var(--text);
      border: 1px solid var(--border);
      padding: 6px 12px;
      border-radius: 8px;
      cursor: pointer;
      font-size: 13px;
    }
    .btn-secondary:hover { border-color: var(--accent); }
    main {
      flex: 1;
      display: grid;
      grid-template-columns: 1fr 370px;
      min-height: 0;
    }
    .chat-col {
      display: flex;
      flex-direction: column;
      min-height: 0;
      border-right: 1px solid var(--border);
    }
    .presets {
      padding: 10px 16px;
      background: var(--panel-2);
      border-bottom: 1px solid var(--border);
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      align-items: center;
    }
    .presets-label {
      font-size: 11px;
      color: var(--muted);
      text-transform: uppercase;
      letter-spacing: 0.05em;
      margin-right: 4px;
    }
    .chip {
      background: var(--panel);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 999px;
      padding: 4px 10px;
      font-size: 12px;
      cursor: pointer;
      transition: border-color 0.15s, background 0.15s;
    }
    .chip:hover {
      border-color: var(--accent);
      background: rgba(56, 189, 248, 0.1);
    }
    .messages {
      flex: 1;
      overflow-y: auto;
      padding: 18px 20px;
      display: flex;
      flex-direction: column;
      gap: 14px;
    }
    .msg {
      max-width: 85%;
      padding: 12px 15px;
      border-radius: 12px;
      line-height: 1.5;
      font-size: 14px;
      white-space: pre-wrap;
      word-break: break-word;
    }
    .msg.user {
      align-self: flex-end;
      background: linear-gradient(135deg, #2563eb, #4f46e5);
      color: #fff;
      border-bottom-right-radius: 4px;
    }
    .msg.agent {
      align-self: flex-start;
      background: var(--panel);
      border: 1px solid var(--border);
      border-bottom-left-radius: 4px;
    }
    .msg.agent table {
      border-collapse: collapse;
      margin: 8px 0;
      font-size: 12.5px;
      width: 100%;
    }
    .msg.agent th, .msg.agent td {
      border: 1px solid var(--border);
      padding: 5px 8px;
      text-align: left;
    }
    .msg.agent th { background: var(--panel-2); color: var(--accent); }
    .tool-trace {
      align-self: flex-start;
      max-width: 85%;
      background: var(--panel-2);
      border: 1px solid var(--border);
      border-left: 3px solid var(--accent-2);
      border-radius: 8px;
      padding: 8px 12px;
      font-size: 12px;
      color: var(--muted);
    }
    .tool-trace summary {
      cursor: pointer;
      color: var(--accent-2);
      font-weight: 600;
    }
    .tool-trace pre {
      margin: 8px 0 0;
      white-space: pre-wrap;
      word-break: break-word;
      color: #cbd5e1;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 11.5px;
    }
    .composer {
      padding: 12px 16px;
      background: var(--panel);
      border-top: 1px solid var(--border);
      display: flex;
      gap: 10px;
    }
    .composer input {
      flex: 1;
      background: var(--bg);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 10px 14px;
      font-size: 14px;
      outline: none;
    }
    .composer input:focus { border-color: var(--accent); }
    .composer button {
      background: var(--accent);
      color: #0f172a;
      border: none;
      border-radius: 10px;
      padding: 10px 18px;
      font-weight: 700;
      font-size: 14px;
      cursor: pointer;
    }
    .composer button:disabled { opacity: 0.5; cursor: not-allowed; }
    .sidebar {
      background: var(--panel-2);
      padding: 16px;
      overflow-y: auto;
      display: flex;
      flex-direction: column;
      gap: 14px;
    }
    .card {
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 14px;
    }
    .card h3 {
      margin: 0 0 10px;
      font-size: 12px;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: var(--muted);
      display: flex;
      justify-content: space-between;
      align-items: center;
    }
    .kv {
      display: grid;
      grid-template-columns: 92px 1fr;
      gap: 6px 8px;
      font-size: 13px;
    }
    .kv .k { color: var(--muted); }
    .kv .v { color: var(--text); font-weight: 500; }
    .empty { color: var(--muted); font-size: 13px; font-style: italic; }
    .shortlist-item {
      padding: 8px 0;
      border-bottom: 1px solid var(--border);
      font-size: 13px;
      display: flex;
      justify-content: space-between;
      gap: 8px;
    }
    .shortlist-item:last-child { border-bottom: none; }
    .total-row {
      margin-top: 10px;
      padding-top: 10px;
      border-top: 1px solid var(--border);
      display: flex;
      justify-content: space-between;
      font-weight: 700;
      font-size: 14px;
      color: var(--green);
    }
    .metrics {
      display: flex;
      gap: 10px;
      font-size: 12px;
      color: var(--muted);
    }
    .metric-pill {
      background: var(--bg);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 6px 10px;
      flex: 1;
    }
    .metric-pill strong { display: block; color: var(--text); font-size: 15px; margin-top: 2px; }
    @media (max-width: 900px) {
      main { grid-template-columns: 1fr; }
      .sidebar { border-top: 1px solid var(--border); }
    }
  </style>
</head>
<body>
  <header>
    <div class="brand">
      <span>CatalogIQ — Product Catalog Research Agent</span>
      <span class="badge">LangChain 1.0.4 · LangGraph 1.0.3</span>
    </div>
    <div class="header-actions">
      <button class="btn-secondary" onclick="resetSession()">Reset Session</button>
    </div>
  </header>

  <main>
    <section class="chat-col">
      <div class="presets">
        <span class="presets-label">Demo Prompts:</span>
        <button class="chip" onclick="sendPrompt('I need a hex bolt')">1. Ambiguous: hex bolt</button>
        <button class="chip" onclick="sendPrompt('Show details for P-0002')">2. Pick P-0002</button>
        <button class="chip" onclick="sendPrompt('Find FST-HB-M12X50')">3. Exact SKU</button>
        <button class="chip" onclick="sendPrompt('Add 2 of P-0001 to my shortlist')">4. Add 2x P-0001</button>
        <button class="chip" onclick="sendPrompt('Add 3 more of P-0001 and 4 of P-0004, then show my shortlist')">5. Batch + Merge</button>
        <button class="chip" onclick="sendPrompt('Show details for P-9999')">6. Error: P-9999</button>
        <button class="chip" onclick="sendPrompt('Add -3 of P-0001 to my shortlist')">7. Error: qty -3</button>
        <button class="chip" onclick="sendPrompt('Search for quantum flux capacitor')">8. No results</button>
      </div>

      <div class="messages" id="messages">
        <div class="msg agent">Welcome! Ask me to search the 63-product catalog, inspect product details, or build your shortlist across turns. Click any demo prompt above or type below.</div>
      </div>

      <form class="composer" onsubmit="handleSubmit(event)">
        <input id="input" type="text" placeholder="Ask about a product, SKU, or shortlist..." autocomplete="off" />
        <button id="sendBtn" type="submit">Send</button>
      </form>
    </section>

    <aside class="sidebar">
      <div class="card">
        <h3>Middleware Telemetry</h3>
        <div class="metrics">
          <div class="metric-pill">Model Calls<strong id="mCalls">0</strong></div>
          <div class="metric-pill">Last Latency<strong id="mLatency">0 ms</strong></div>
        </div>
      </div>

      <div class="card">
        <h3>Selected Product (State)</h3>
        <div id="selectedBox" class="empty">None selected yet.</div>
      </div>

      <div class="card">
        <h3>Shortlist (Custom Reducer State)</h3>
        <div id="shortlistBox" class="empty">Shortlist is empty.</div>
      </div>
    </aside>
  </main>

  <script>
    const messagesEl = document.getElementById("messages");
    const inputEl = document.getElementById("input");
    const sendBtn = document.getElementById("sendBtn");

    function escapeHtml(text) {
      return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    }

    function renderSimpleMarkdown(text) {
      let html = escapeHtml(text);
      html = html.replace(/\\*\\*(.+?)\\*\\*/g, "<strong>$1</strong>");
      html = html.replace(/`([^`]+)`/g, "<code>$1</code>");
      return html;
    }

    function appendMessage(role, text) {
      const div = document.createElement("div");
      div.className = "msg " + role;
      div.innerHTML = role === "agent" ? renderSimpleMarkdown(text) : escapeHtml(text);
      messagesEl.appendChild(div);
      messagesEl.scrollTop = messagesEl.scrollHeight;
      return div;
    }

    function appendToolTrace(trace) {
      const details = document.createElement("details");
      details.className = "tool-trace";
      const summary = document.createElement("summary");
      summary.textContent = "Tool: " + trace.name + "(" + JSON.stringify(trace.args) + ")";
      const pre = document.createElement("pre");
      pre.textContent = trace.output;
      details.appendChild(summary);
      details.appendChild(pre);
      messagesEl.appendChild(details);
      messagesEl.scrollTop = messagesEl.scrollHeight;
    }

    function updateStatePanel(data) {
      document.getElementById("mCalls").textContent = data.middleware.call_count;
      document.getElementById("mLatency").textContent = data.middleware.last_latency_ms.toFixed(0) + " ms";

      const sel = data.selected_product;
      const selBox = document.getElementById("selectedBox");
      if (!sel) {
        selBox.className = "empty";
        selBox.textContent = "None selected yet.";
      } else {
        selBox.className = "kv";
        const priceStr = sel.price !== null && sel.price !== undefined ? (sel.currency + " " + Number(sel.price).toFixed(2)) : "Price TBD";
        selBox.innerHTML = `
          <div class="k">ID</div><div class="v">${escapeHtml(sel.id)}</div>
          <div class="k">Code</div><div class="v">${escapeHtml(sel.code || "")}</div>
          <div class="k">Name</div><div class="v">${escapeHtml(sel.name || "")}</div>
          <div class="k">Category</div><div class="v">${escapeHtml(sel.category || "")}</div>
          <div class="k">Price</div><div class="v">${escapeHtml(priceStr)} / ${escapeHtml(sel.uom || "")}</div>
          <div class="k">Stock</div><div class="v">${sel.stock === null || sel.stock === undefined ? "Unrecorded" : sel.stock}</div>
        `;
      }

      const sl = data.shortlist || [];
      const slBox = document.getElementById("shortlistBox");
      if (!sl.length) {
        slBox.className = "empty";
        slBox.textContent = "Shortlist is empty.";
      } else {
        slBox.className = "";
        let total = 0;
        let hasUnpriced = false;
        let html = "";
        for (const item of sl) {
          const hasPrice = item.price !== null && item.price !== undefined;
          const lineTotal = hasPrice ? item.price * item.quantity : null;
          if (hasPrice) total += lineTotal;
          else hasUnpriced = true;
          html += `
            <div class="shortlist-item">
              <div>
                <strong>${escapeHtml(item.id)}</strong> · ${escapeHtml(item.name)}<br/>
                <span style="color:var(--muted);font-size:12px;">Qty: ${item.quantity} ${escapeHtml(item.uom || "")}</span>
              </div>
              <div style="text-align:right;font-weight:600;">
                ${hasPrice ? (escapeHtml(item.currency || "MYR") + " " + lineTotal.toFixed(2)) : "TBD"}
              </div>
            </div>
          `;
        }
        html += `<div class="total-row"><span>Running Total${hasUnpriced ? " (excl. TBD)" : ""}</span><span>MYR ${total.toFixed(2)}</span></div>`;
        slBox.innerHTML = html;
      }
    }

    async function sendPrompt(text) {
      const cleaned = text.trim();
      if (!cleaned) return;
      appendMessage("user", cleaned);
      inputEl.value = "";
      sendBtn.disabled = true;
      const thinkingEl = appendMessage("agent", "Thinking...");

      try {
        const res = await fetch("/api/chat", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ message: cleaned })
        });
        const data = await res.json();
        thinkingEl.remove();
        if (!res.ok) {
          appendMessage("agent", "Error: " + (data.error || res.statusText));
          return;
        }
        for (const trace of data.tool_traces || []) {
          appendToolTrace(trace);
        }
        appendMessage("agent", data.reply || "");
        updateStatePanel(data);
      } catch (err) {
        thinkingEl.remove();
        appendMessage("agent", "Network error: " + err.message);
      } finally {
        sendBtn.disabled = false;
        inputEl.focus();
      }
    }

    function handleSubmit(e) {
      e.preventDefault();
      sendPrompt(inputEl.value);
    }

    async function resetSession() {
      const res = await fetch("/api/reset", { method: "POST" });
      const data = await res.json();
      messagesEl.innerHTML = '<div class="msg agent">Session reset. Ask me to search the catalog or manage a fresh shortlist!</div>';
      updateStatePanel(data);
    }
  </script>
</body>
</html>
"""


class WebAgentSession:
    """Thread-safe manager bridging sync HTTP requests to the async LangGraph agent."""

    def __init__(self, model: Optional[Any] = None) -> None:
        self._middleware = CatalogModelMiddleware()
        self._agent = build_catalog_agent(model=model, middleware=[self._middleware])
        self._thread_id = f"web-{uuid.uuid4().hex[:8]}"
        self._msg_cursor = 0
        self._lock = threading.Lock()
        self._loop = asyncio.new_event_loop()
        self._loop_thread = threading.Thread(target=self._loop.run_forever, daemon=True)
        self._loop_thread.start()

    def close(self) -> None:
        if self._loop.is_running():
            self._loop.call_soon_threadsafe(self._loop.stop)
            self._loop_thread.join(timeout=2)

    def reset(self) -> Dict[str, Any]:
        with self._lock:
            self._thread_id = f"web-{uuid.uuid4().hex[:8]}"
            self._msg_cursor = 0
            return {
                "selected_product": None,
                "shortlist": [],
                "middleware": {
                    "call_count": self._middleware.call_count,
                    "last_latency_ms": self._middleware.last_latency_ms,
                },
            }

    def chat(self, user_text: str) -> Dict[str, Any]:
        with self._lock:
            fut = asyncio.run_coroutine_threadsafe(
                self._agent.ainvoke(
                    {"messages": [{"role": "user", "content": user_text}]},
                    config={"configurable": {"thread_id": self._thread_id}},
                ),
                self._loop,
            )
            state = fut.result(timeout=120)
            new_msgs = state["messages"][self._msg_cursor :]
            self._msg_cursor = len(state["messages"])

            calls_by_id: Dict[str, Dict[str, Any]] = {}
            tool_traces: List[Dict[str, Any]] = []
            reply = ""

            for m in new_msgs:
                if isinstance(m, HumanMessage):
                    continue
                if isinstance(m, AIMessage) and m.tool_calls:
                    for tc in m.tool_calls:
                        calls_by_id[tc["id"]] = {"name": tc["name"], "args": tc["args"]}
                elif isinstance(m, ToolMessage):
                    meta = calls_by_id.get(m.tool_call_id, {"name": m.name or "tool", "args": {}})
                    tool_traces.append(
                        {
                            "name": meta["name"],
                            "args": meta["args"],
                            "output": m.content,
                        }
                    )
                elif isinstance(m, AIMessage) and m.content:
                    reply = str(m.content)

            return {
                "reply": reply,
                "tool_traces": tool_traces,
                "selected_product": state.get("selected_product"),
                "shortlist": state.get("shortlist") or [],
                "middleware": {
                    "call_count": self._middleware.call_count,
                    "last_latency_ms": round(self._middleware.last_latency_ms, 1),
                },
            }


def make_handler(session: WebAgentSession):
    class CatalogWebHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _send_json(self, status: int, payload: Dict[str, Any]) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/" or self.path == "/index.html":
                body = HTML_PAGE.encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            if self.path == "/api/reset":
                self._send_json(HTTPStatus.OK, session.reset())
                return
            if self.path == "/api/chat":
                try:
                    data = json.loads(raw.decode("utf-8"))
                    message = str(data.get("message", "")).strip()
                    if not message:
                        self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Message cannot be empty."})
                        return
                    result = session.chat(message)
                    self._send_json(HTTPStatus.OK, result)
                except Exception as exc:
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

    return CatalogWebHandler


def main() -> None:
    parser = argparse.ArgumentParser(description="Run local Web GUI for CatalogIQ agent")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    session = WebAgentSession()
    server = ThreadingHTTPServer((args.host, args.port), make_handler(session))
    print(f"CatalogIQ Web UI running at http://{args.host}:{args.port}")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping server...")
    finally:
        server.server_close()
        session.close()


if __name__ == "__main__":
    main()
