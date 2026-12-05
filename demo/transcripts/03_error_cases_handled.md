# Demo 3: Graceful Error Handling

> Mode: `Deterministic DemoToolCallingModel driving real LangGraph create_agent + tools + reducer` | LangChain `create_agent` + `CatalogModelMiddleware`

## Turn 1
**User:** Show details for P-9999

**Tool Call:** `get_product_details({"product_id": "P-9999"})`
**Tool Result (get_product_details):**
```json
{"status": "error", "error": "product_not_found", "product_id": "P-9999", "message": "Product 'P-9999' was not found in the catalog. Try searching by name or SKU first."}
```

**Agent:**
Error (product_not_found): Product 'P-9999' was not found in the catalog. Try searching by name or SKU first.

## Turn 2
**User:** Add -3 of P-0001 to my shortlist

**Tool Call:** `add_to_shortlist({"product_id": "P-0001", "quantity": -3})`
**Tool Result (add_to_shortlist):**
```json
{"status": "error", "error": "invalid_quantity", "product_id": "P-0001", "quantity": -3, "message": "Invalid quantity '-3' for 'P-0001'. Quantity must be a positive whole number."}
```

**Agent:**
Error (invalid_quantity): Invalid quantity '-3' for 'P-0001'. Quantity must be a positive whole number.

## Turn 3
**User:** Search for quantum flux capacitor

**Tool Call:** `search_products({"query": "quantum flux capacitor"})`
**Tool Result (search_products):**
```json
{"status": "no_results", "query": "quantum flux capacitor", "message": "No products matched 'quantum flux capacitor'. Try broader terms, a product code, or browse one of the available categories.", "categories": ["Adhesives & Sealants", "Cables & Wiring", "Circuit Protection", "Electrical", "Electricals", "Fasteners", "Hand Tools", "Plumbing", "Power Tools", "Safety Equipment"]}
```

**Agent:**
No products matched 'quantum flux capacitor'. Try broader terms, a product code, or browse one of the available categories. Available categories: Adhesives & Sealants, Cables & Wiring, Circuit Protection, Electrical, Electricals, Fasteners, Hand Tools, Plumbing, Power Tools, Safety Equipment.

---
## Final Agent State Snapshot
- `middleware.call_count`: `6`
- `selected_product`: `None`
- `shortlist`: `[]`
