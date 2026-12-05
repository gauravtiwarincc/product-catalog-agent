# Demo 2: Multi-Turn State & Shortlist Merging (with Batch Add)

> Mode: `Deterministic DemoToolCallingModel driving real LangGraph create_agent + tools + reducer` | LangChain `create_agent` + `CatalogModelMiddleware`

## Turn 1
**User:** Find FST-HB-M12X50

**Tool Call:** `search_products({"query": "FST-HB-M12X50"})`
**Tool Result (search_products):**
```json
{"status": "auto_selected", "query": "FST-HB-M12X50", "selected_product": {"id": "P-0001", "code": "FST-HB-M12X50", "name": "Hex Bolt M12 x 50mm", "category": "Fasteners", "price": 1.85, "currency": "MYR", "uom": "PCS", "stock": 420, "description": "Grade 8.8 zinc-plated hexagon head bolt, coarse thread, 50mm shank."}, "score": 1.2599, "confidence": 1.0, "message": "Auto-selected P-0001 (Hex Bolt M12 x 50mm) with confidence 1.00."}
```

**Agent:**
Found exact/high-confidence match **P-0001** (`FST-HB-M12X50` — Hex Bolt M12 x 50mm). Selected it for you.

## Turn 2
**User:** Add 2 of them to my shortlist

**Tool Call:** `add_to_shortlist({"product_id": "P-0001", "quantity": 2})`
**Tool Result (add_to_shortlist):**
```json
{"status": "ok", "action": "added", "added": [{"id": "P-0001", "name": "Hex Bolt M12 x 50mm", "quantity": 2}], "warnings": []}
```

**Agent:**
Updated shortlist (added): 2 x P-0001 (Hex Bolt M12 x 50mm).

## Turn 3
**User:** Add 3 more of P-0001 and 4 of P-0004, then show my shortlist

**Tool Call:** `add_to_shortlist({"items": [{"product_id": "P-0001", "quantity": 3}, {"product_id": "P-0004", "quantity": 4}]})`
**Tool Result (add_to_shortlist):**
```json
{"status": "ok", "action": "added", "added": [{"id": "P-0001", "name": "Hex Bolt M12 x 50mm", "quantity": 3}, {"id": "P-0004", "name": "Hex Nut M12", "quantity": 4}], "warnings": []}
```
**Tool Call:** `get_shortlist({})`
**Tool Result (get_shortlist):**
```json
{"status": "ok", "items": [{"id": "P-0001", "code": "FST-HB-M12X50", "name": "Hex Bolt M12 x 50mm", "quantity": 5, "unit_price": 1.85, "line_total": 9.25, "uom": "PCS"}, {"id": "P-0004", "code": "FST-HN-M12", "name": "Hex Nut M12", "quantity": 4, "unit_price": 0.35, "line_total": 1.4, "uom": "PCS"}], "item_count": 2, "total_units": 9, "running_total": 10.65, "currency": "MYR"}
```

**Agent:**
Current shortlist:
- P-0001 (Hex Bolt M12 x 50mm): qty 5 -> MYR 9.25
- P-0004 (Hex Nut M12): qty 4 -> MYR 1.40
**Running total:** MYR 10.65 (9 total units)

---
## Final Agent State Snapshot
- `middleware.call_count`: `7`
- `selected_product`: `P-0001`
- `shortlist`: `[{"id": "P-0001", "code": "FST-HB-M12X50", "name": "Hex Bolt M12 x 50mm", "price": 1.85, "currency": "MYR", "uom": "PCS", "stock": 420, "quantity": 5}, {"id": "P-0004", "code": "FST-HN-M12", "name": "Hex Nut M12", "price": 0.35, "currency": "MYR", "uom": "PCS", "stock": 2400, "quantity": 4}]`
