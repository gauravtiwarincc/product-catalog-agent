# Demo 3: Graceful Error Handling

> Mode: `Live LLM (ChatOpenAI)` | LangChain `create_agent` + `CatalogModelMiddleware`

## Turn 1
**User:** Show details for P-9999

**Tool Call:** `get_product_details({"product_id": "P-9999"})`
**Tool Result (get_product_details):**
```json
{"status": "error", "error": "product_not_found", "product_id": "P-9999", "message": "Product 'P-9999' was not found in the catalog. Try searching by name or SKU first."}
```

**Agent:**
I’m sorry, but **product P‑9999 could not be found** in the catalog.  

You can try one of the following:

* **Search by name, description, or SKU** (e.g., “wireless headphones” or “SKU 12345”) using a keyword or phrase.  
* Double‑check the product ID for any typos and resend it.

Let me know what you’d like to look up, and I’ll fetch the details for you!

## Turn 2
**User:** Add -3 of P-0001 to my shortlist


**Agent:**
I’m unable to add that request because the quantity you specified is **invalid** – quantities must be positive whole numbers (1, 2, 3, …).  

If you’d like to add product **P‑0001** to your shortlist, just let me know the correct quantity (e.g., “add 3 of P‑0001”) and I’ll take care of it.

## Turn 3
**User:** Search for quantum flux capacitor

**Tool Call:** `search_products({"category": null, "query": "quantum flux capacitor"})`
**Tool Result (search_products):**
```json
{"status": "no_results", "query": "quantum flux capacitor", "message": "No products matched 'quantum flux capacitor'. Try broader terms, a product code, or browse one of the available categories.", "categories": ["Adhesives & Sealants", "Cables & Wiring", "Circuit Protection", "Electrical", "Electricals", "Fasteners", "Hand Tools", "Plumbing", "Power Tools", "Safety Equipment"]}
```

**Agent:**
I couldn’t find any items that match **“quantum flux capacitor.”**  

Here are a few ways we can move forward:

1. **Try a broader search term** – maybe just “flux capacitor,” “capacitor,” or “quantum component.”
2. **Search by a product code or SKU** if you have one.
3. **Browse a relevant category** – you can start with any of the following sections that often contain capacitors or related parts:  

- **Circuit Protection**  
- **Electrical**  
- **Electricals**  
- **Power Tools** (for accessories)  

Let me know which approach you’d like to take, or give me another keyword, and I’ll look it up for you!

---
## Final Agent State Snapshot
- `middleware.call_count`: `5`
- `selected_product`: `None`
- `shortlist`: `[]`
