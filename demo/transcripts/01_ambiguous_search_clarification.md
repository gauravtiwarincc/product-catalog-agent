# Demo 1: Ambiguous Search -> Clarification -> Selection

> Mode: `Deterministic DemoToolCallingModel driving real LangGraph create_agent + tools + reducer` | LangChain `create_agent` + `CatalogModelMiddleware`

## Turn 1
**User:** I need a hex bolt

**Tool Call:** `search_products({"query": "hex bolt"})`
**Tool Result (search_products):**
```json
{"status": "needs_clarification", "query": "hex bolt", "question": "I found 5 possible matches for 'hex bolt'. Which product would you like to inspect?", "results": [{"id": "P-0009", "code": "FST-HB-M16X80", "name": "Hex Bolt M16 x 80mm", "category": "Fasteners", "price": 4.1, "currency": "MYR", "uom": "PCS", "stock": 95, "score": 1.0139, "confidence": 1.0}, {"id": "P-0001", "code": "FST-HB-M12X50", "name": "Hex Bolt M12 x 50mm", "category": "Fasteners", "price": 1.85, "currency": "MYR", "uom": "PCS", "stock": 420, "score": 1.0078, "confidence": 1.0}, {"id": "P-0003", "code": "FST-HB-M10X40", "name": "Hex Bolt M10 x 40mm", "category": "Fasteners", "price": 1.4, "currency": "MYR", "uom": "PCS", "stock": 610, "score": 1.0074, "confidence": 1.0}, {"id": "P-0002", "code": "FST-HB-M12X50-HD", "name": "Hex Bolt M12 x 50mm HD", "category": "Fasteners", "price": 2.65, "currency": "MYR", "uom": "PCS", "stock": 180, "score": 0.9958, "confidence": 0.9958}, {"id": "P-0004", "code": "FST-HN-M12", "name": "Hex Nut M12", "category": "Fasteners", "price": 0.35, "currency": "MYR", "uom": "PCS", "stock": 2400, "score": 0.5938, "confidence": 0.5938}]}
```

**Agent:**
I found 5 possible matches for 'hex bolt'. Which product would you like to inspect?
1. **P-0009** (`FST-HB-M16X80`) — Hex Bolt M16 x 80mm | MYR 4.10 | Stock: 95
2. **P-0001** (`FST-HB-M12X50`) — Hex Bolt M12 x 50mm | MYR 1.85 | Stock: 420
3. **P-0003** (`FST-HB-M10X40`) — Hex Bolt M10 x 40mm | MYR 1.40 | Stock: 610
4. **P-0002** (`FST-HB-M12X50-HD`) — Hex Bolt M12 x 50mm HD | MYR 2.65 | Stock: 180
5. **P-0004** (`FST-HN-M12`) — Hex Nut M12 | MYR 0.35 | Stock: 2400

## Turn 2
**User:** Let's inspect P-0002

**Tool Call:** `get_product_details({"product_id": "P-0002"})`
**Tool Result (get_product_details):**
```json
{"status": "ok", "product": {"id": "P-0002", "code": "FST-HB-M12X50-HD", "name": "Hex Bolt M12 x 50mm HD", "category": "Fasteners", "price": 2.65, "currency": "MYR", "uom": "PCS", "stock": 180, "description": "Hot-dip galvanised heavy-duty hexagon head bolt for outdoor structural use."}}
```

**Agent:**
**P-0002 — Hex Bolt M12 x 50mm HD** (`FST-HB-M12X50-HD`)
- Category: Fasteners
- Price: MYR 2.65 per PCS
- Stock: 180
- Description: Hot-dip galvanised heavy-duty hexagon head bolt for outdoor structural use.

---
## Final Agent State Snapshot
- `middleware.call_count`: `4`
- `selected_product`: `P-0002`
- `shortlist`: `[]`
