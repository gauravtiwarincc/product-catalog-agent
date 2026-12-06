# Product Catalog Research Agent

Conversational AI agent for searching a messy industrial product catalog, resolving ambiguous queries, inspecting product details, and managing a multi-turn shortlist with LangChain (`1.0.4`) and LangGraph (`1.0.3`).

> Starter catalog data (`data/products.json`, `catalog/service.py`, `eval/queries.json`) is kept completely unmodified.

## Project Structure

```text
catalog/                 # Unmodified starter CatalogService & ProductNotFound
data/                    # Unmodified 63-product catalog export (products.json)
eval/
  queries.json           # Unmodified 20 query -> expected_id evaluation pairs
  run_eval.py            # Evaluates search_products before & after tuning
state/
  schema.py              # AgentState TypedDict & add_shortlist_items custom reducer
services/
  catalog_client.py      # Defensive facade over CatalogService + 2000-char compaction
  hybrid_search.py       # HybridSearchService (FastEmbed dense + keyword/regex)
tools/
  catalog_tools.py       # search_products (async), get_product_details, add_to_shortlist, get_shortlist
agent/
  prompts.py             # System prompt governing tool selection & clarification ownership
  middleware.py          # CatalogModelMiddleware wrapping sync/async model calls
  graph.py               # Agent built via langchain.agents.create_agent
  cli.py                 # Interactive multi-turn CLI
demo/
  run_demo.py            # Generates the 3 demo transcripts through the agent graph
  transcripts/           # Saved transcripts for Scenarios 1, 2, and 3
tests/                   # Pytest verification, reducer, tool, and end-to-end agent tests
WRITEUP.md               # 1-2 page engineering write-up answering questions (a)-(e)
```

## Setup

Python **3.11+** is recommended.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

> Note: `requirements.txt` pins `langgraph-prebuilt==1.0.4` alongside `langchain==1.0.4` and `langgraph==1.0.3` to avoid a `langgraph.runtime.ExecutionInfo` `ImportError` introduced in newer `langgraph-prebuilt` releases.

For interactive live-LLM usage, copy `.env.example` to `.env` and set either `OPENAI_API_KEY` or `ANTHROPIC_API_KEY`:

```bash
cp .env.example .env
```

## How to Run

### 1. Run Tests
```bash
pytest -v
```

### 2. Run Search Evaluation (`eval/queries.json`)
Runs `search_products` over all 20 eval queries and prints `CatalogService` baseline vs. Hybrid V1 (before tuning) vs. Hybrid V2 (after tuning), including failing query names:
```bash
python -m eval.run_eval
```

### 3. Generate / View Demo Transcripts
Runs all 3 required demo scenarios (ambiguous clarification, multi-turn shortlist merging + batch add, and graceful error handling) through the real `create_agent` graph:
```bash
python -m demo.run_demo
# Or with a live LLM configured in .env:
python -m demo.run_demo --live
```
Saved transcripts are in `demo/transcripts/`.

### 4. Run Interactive Agent CLI
Requires `OPENAI_API_KEY` or `ANTHROPIC_API_KEY` in `.env`:
```bash
python -m agent.cli
```

### 5. Run Local Web GUI (Great for Interactive Testing & Demo Recording)
Starts a zero-dependency web UI at `http://127.0.0.1:8000` with one-click demo prompts, tool call traces, and a live `AgentState` (`selected_product` + `shortlist` + middleware telemetry) sidebar:
```bash
python -m agent.web
```

## Bonus Feature Implemented

- **Batch operations:** `add_to_shortlist` accepts an `items` list (e.g. `"add 5 of P-0001 and 3 of P-0004"`) in a single turn, and `add_shortlist_items` merges duplicate IDs and sums quantities deterministically.
