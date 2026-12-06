# Demo 2: Multi-Turn State & Shortlist Merging (with Batch Add)

> Mode: `Live LLM (ChatOpenAI)` | LangChain `create_agent` + `CatalogModelMiddleware`

## Turn 1
**User:** Find FST-HB-M12X50

**Tool Call:** `search_products({"category": null, "query": "FST-HB-M12X50"})`
**Tool Result (search_products):**
```json
{"status": "auto_selected", "query": "FST-HB-M12X50", "selected_product": {"id": "P-0001", "code": "FST-HB-M12X50", "name": "Hex Bolt M12 x 50mm", "category": "Fasteners", "price": 1.85, "currency": "MYR", "uom": "PCS", "stock": 420, "description": "Grade 8.8 zinc-plated hexagon head bolt, coarse thread, 50mm shank."}, "score": 1.2599, "confidence": 1.0, "message": "Auto-selected P-0001 (Hex Bolt M12 x 50mm) with confidence 1.00."}
```

**Agent:**
Here’s the product that matches **FST‑HB‑M12X50**:

| **Product ID** | **Code** | **Name** | **Category** | **Price** | **UOM** | **Stock** |
|----------------|----------|----------|--------------|-----------|---------|-----------|
| **P‑0001** | FST‑HB‑M12X50 | Hex Bolt M12 × 50 mm | Fasteners | **MYR 1.85** per PCS | PCS | 420 units |

**Description:** Grade 8.8 zinc‑plated hexagon head bolt, coarse thread, 50 mm shank.

Would you like to:

1. **Add this item to your shortlist** (specify quantity), or  
2. **View more details** (e.g., dimensions, material), or  
3. **Search for something else**?

## Turn 2
**User:** Add 2 of them to my shortlist

**Tool Call:** `add_to_shortlist({"product_id": "P-0001", "quantity": 2})`
**Tool Result (add_to_shortlist):**
```json
{"status": "ok", "action": "added", "added": [{"id": "P-0001", "name": "Hex Bolt M12 x 50mm", "quantity": 2}], "warnings": []}
```

**Agent:**
✅ Added **2 × P‑0001 (Hex Bolt M12 × 50 mm)** to your shortlist.

Your current shortlist now contains:

| Product ID | Name | Quantity | Unit Price (MYR) | Sub‑total (MYR) |
|------------|------|----------|------------------|----------------|
| P‑0001 | Hex Bolt M12 × 50 mm | 2 | 1.85 | 3.70 |

**Running total:** **MYR 3.70**

Let me know if you’d like to:

- Add more items (just give the product code or name and quantity),  
- View the full shortlist again,  
- Remove or change quantities, or  
- Search for another product.

## Turn 3
**User:** Add 3 more of P-0001 and 4 of P-0004, then show my shortlist

**Tool Call:** `search_products({"category": null, "query": "P-0004"})`
**Tool Result (search_products):**
```json
{"status": "auto_selected", "query": "P-0004", "selected_product": {"id": "P-0004", "code": "FST-HN-M12", "name": "Hex Nut M12", "category": "Fasteners", "price": 0.35, "currency": "MYR", "uom": "PCS", "stock": 2400, "description": "Grade 8 zinc-plated hexagon nut to suit M12 coarse thread."}, "score": 0.991, "confidence": 0.991, "message": "Auto-selected P-0004 (Hex Nut M12) with confidence 0.99."}
```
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
### Your Updated Shortlist

| Product ID | Code | Name | Quantity | Unit Price (MYR) | Sub‑total (MYR) |
|------------|------|------|----------|------------------|----------------|
| **P‑0001** | FST‑HB‑M12X50 | Hex Bolt M12 × 50 mm | **5** | 1.85 | **9.25** |
| **P‑0004** | FST‑HN‑M12 | Hex Nut M12 | **4** | 0.35 | **1.40** |

**Running total:** **MYR 10.65** (9 items total)

Let me know if you’d like to:

- Add more products,  
- Adjust quantities or remove items,  
- Proceed to checkout, or  
- Search for something else.

---
## Final Agent State Snapshot
- `middleware.call_count`: `8`
- `selected_product`: `P-0004`
- `shortlist`: `[{"id": "P-0001", "code": "FST-HB-M12X50", "name": "Hex Bolt M12 x 50mm", "price": 1.85, "currency": "MYR", "uom": "PCS", "stock": 420, "quantity": 5}, {"id": "P-0004", "code": "FST-HN-M12", "name": "Hex Nut M12", "price": 0.35, "currency": "MYR", "uom": "PCS", "stock": 2400, "quantity": 4}]`
