"""Evaluation harness running search_products over eval/queries.json before & after tuning."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

from langchain_core.messages import ToolMessage
from langgraph.types import Command

from catalog import CatalogService
from services.catalog_client import CatalogClient
from services.hybrid_search import HybridSearchConfig, HybridSearchService
from tools.catalog_tools import create_catalog_tools

EVAL_PATH = Path(__file__).resolve().parent / "queries.json"


def _extract_top1(tool_result: Any) -> Tuple[str | None, str]:
    if isinstance(tool_result, Command):
        update = tool_result.update or {}
        selected = update.get("selected_product") or {}
        return selected.get("id"), "auto_selected"
    if isinstance(tool_result, ToolMessage):
        data = json.loads(tool_result.content)
        status = data.get("status", "unknown")
        results = data.get("results") or []
        top_id = results[0]["id"] if results else None
        return top_id, status
    if isinstance(tool_result, dict):
        status = tool_result.get("status", "unknown")
        results = tool_result.get("results") or []
        top_id = results[0]["id"] if results else None
        return top_id, status
    return None, "unknown"


async def evaluate_config(label: str, config: HybridSearchConfig) -> Dict[str, Any]:
    queries = json.loads(EVAL_PATH.read_text(encoding="utf-8"))
    client = CatalogClient()
    searcher = HybridSearchService(client=client, config=config)
    tools = create_catalog_tools(search_service=searcher, catalog_client=client)
    search_products_tool = tools[0]

    passed = 0
    failed: List[Dict[str, Any]] = []
    rows: List[Dict[str, Any]] = []

    for idx, entry in enumerate(queries):
        query = entry["query"]
        expected = entry["expected_id"]
        res = await search_products_tool.ainvoke(
            {
                "name": "search_products",
                "args": {"query": query, "state": {}},
                "id": f"eval-{idx}",
                "type": "tool_call",
            }
        )
        top1, status = _extract_top1(res)
        ok = top1 == expected
        if ok:
            passed += 1
        else:
            failed.append({"query": query, "expected": expected, "got": top1, "status": status})
        rows.append({"query": query, "expected": expected, "got": top1, "status": status, "ok": ok})

    return {
        "label": label,
        "backend": searcher.backend_name,
        "passed": passed,
        "total": len(queries),
        "failed": failed,
        "rows": rows,
    }


def evaluate_catalog_service_baseline() -> Dict[str, Any]:
    queries = json.loads(EVAL_PATH.read_text(encoding="utf-8"))
    svc = CatalogService(page_mode="strict")
    passed = 0
    failed: List[Dict[str, Any]] = []
    for entry in queries:
        hits = svc.search(entry["query"], limit=5)
        top1 = hits[0]["id"] if hits else None
        if top1 == entry["expected_id"]:
            passed += 1
        else:
            failed.append({"query": entry["query"], "expected": entry["expected_id"], "got": top1})
    return {"label": "CatalogService baseline", "passed": passed, "total": len(queries), "failed": failed}


async def main() -> None:
    baseline = evaluate_catalog_service_baseline()
    print(f"=== {baseline['label']}: {baseline['passed']}/{baseline['total']} ===")
    print("Failing queries:", [f["query"] for f in baseline["failed"]])
    print()

    # Before tuning: equal semantic/keyword weighting, loose dual-match floor (any kw > 0),
    # and passing through CatalogService description hits (introduces stopword noise).
    before_cfg = HybridSearchConfig(
        w_semantic=0.55,
        w_keyword=0.45,
        exact_match_bonus=0.35,
        dual_match_bonus=0.15,
        dual_semantic_floor=0.45,
        dual_keyword_floor=0.01,
        auto_select_threshold=0.85,
        auto_select_margin=0.08,
        use_catalog_description_hits=True,
        square_partial_token_ratio=False,
    )

    # After tuning: emphasize semantic signal (0.65 vs 0.35), require meaningful keyword
    # match (dual_keyword_floor=0.35) for dual-match bonus, and drop noisy description hits.
    after_cfg = HybridSearchConfig()

    for label, cfg in [
        ("Hybrid V1 (Before Tuning)", before_cfg),
        ("Hybrid V2 (After Tuning)", after_cfg),
    ]:
        report = await evaluate_config(label, cfg)
        print(f"=== {report['label']} [{report['backend']}]: {report['passed']}/{report['total']} ===")
        for r in report["rows"]:
            mark = "OK  " if r["ok"] else "FAIL"
            print(f"  {mark} | {r['query']!r:34} | exp={r['expected']} got={str(r['got']):7} | {r['status']}")
        print("Failing query names:", [f["query"] for f in report["failed"]])
        print()


if __name__ == "__main__":
    asyncio.run(main())
