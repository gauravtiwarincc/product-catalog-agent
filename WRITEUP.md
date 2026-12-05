# Product Catalog Research Agent — Engineering Write-Up

## a. Hybrid Search Scoring Formula, Thresholds, and Trade-Offs

`search_products` combines two complementary signals over normalized product records into one unified score:

```text
score = (0.70 * semantic_score)
      + (0.30 * keyword_score)
      + (0.35 if exact_match else 0.0)
      + (0.15 if (semantic_score >= 0.55 and keyword_score >= 0.35) else 0.0)
```

- **Semantic (`semantic_score` in `[0, 1]`):** Cosine similarity from local dense embeddings (`fastembed` `BAAI/bge-small-en-v1.5`, with automatic TF-IDF fallback if offline) computed over clean `"{name}. {description}"` text (stripping SKU/category prefixes that otherwise dilute short-text embeddings across items in the same category).
- **Keyword (`keyword_score` in `[0, 1]`):** Substring, regex boundary, and normalized token overlap strictly on `name` and `code`. `normalize_code()` collapses Unicode en-dashes (`\u2013` in `MCB–63A–C`), trims trailing whitespace (`"CBL-PVC-25 "`), lowercases (`sw-2g-13a`), and expands unit/compact forms (`6mm` ↔ `6.0mm`, `wd40` ↔ `wd-40`). Partial token overlap is squared (`(overlap / len(q_tokens)) ** 2`) so a single generic word (e.g., `"protection"` in `"disposable hand protection"`) does not outweigh a strong semantic match.
- **Exact & dual-match bonuses:** `+0.35` when the normalized query exactly equals `code` or `name`; `+0.15` when both semantic (`>= 0.55`) and keyword (`>= 0.35`) independently agree.
- **Thresholds and auto-select rule:** Candidates below `min_relevance = 0.43` (calibrated above `bge-small-en-v1.5`'s ~`0.54` unrelated-query cosine floor × `0.70`) are discarded. The top match is **auto-selected** only when:
  1. Only one candidate in the top 5 is an `exact_match` (`not multiple_exact`),
  2. The top-1 lead over top-2 is at least `auto_select_margin = 0.08`, and
  3. Either `exact_match` is true or `score >= auto_select_threshold (0.85)`.
- **Accepted trade-off & when auto-select goes wrong:** Raising `w_semantic` (`0.70`) and enforcing a `0.08` margin makes the agent conservative on multi-word queries like `"tape measure 5m"` (which moved from auto-select to `needs_clarification` in V2), increasing user confirmation turns slightly in exchange for avoiding silent wrong picks. Auto-select would still go wrong if a user enters a short partial SKU that happens to exact-match a legacy alias while intending a newer variant, or if a catalog has a single noisy row passing `0.85` with no close second neighbor.
- **2,000-character tool output budget:** Raw `P-0061` is 3,808 chars JSON due to its 3,635-char `description`. In search lists we omit `description` completely; in `get_product_details`, `compact_product_detail()` preserves `id`, `code`, `name`, `category`, `price`, `currency`, `uom`, and `stock` intact and binary-search-truncates `description` (adding `"description_truncated": true`) so every tool response stays under 2,000 chars.

## b. What I Verified About `CatalogService` (and What Was Broken)

Before building tools on `CatalogService`, I wrote `tests/test_catalog_verification.py` against `catalog/service.py` and `data/products.json` and found both API and data issues:

1. **`CatalogService.search(..., category=...)` silently ignores `category` (Bug):** In `catalog/service.py` lines 120–129, `search()` filters `rows` by `category` and logs `candidates=%d`, then calls `self._index.lookup(query)` which searches `self._rows` instead of `rows`. Calling `svc.search("cable", category="Plumbing")` returns `"Cables & Wiring"` products. I verified this with a unit test and fixed it in our `services/catalog_client.py` facade without modifying `catalog/service.py`.
2. **`page_mode="legacy"` out-of-bounds pagination (Bug):** With `page_mode="legacy"`, `min(offset // limit, pages - 1)` clamps out-of-range offsets (e.g., `offset=100`) to the last page instead of returning `[]`. Our facade pins `page_mode="strict"`.
3. **Mutable internal dictionaries:** `get_product()` returns a direct reference to `self._by_id[product_id]`, so mutating the returned dict corrupts the in-memory catalog. `CatalogClient` returns shallow copies.
4. **Catalog data anomalies in `data/products.json`:**
   - Trailing space in `P-0011` (`"CBL-PVC-25 "`), Unicode en-dashes in `P-0024` (`"MCB\u201363A\u2013C"`), and case-only SKU collision (`P-0030` `"SW-2G-13A"` vs `P-0031` `"sw-2g-13a"`).
   - Swapped `code`/`name` fields (`P-0055` has `code="Multi Purpose Lubricant Spray"`, `name="WD-40/400ML"`; `P-0042` is a legacy brand stub `name="TORQMAX"` with `"No specification recorded"` while `P-0043` has `code="TORQMAX"`).
   - `null` prices (`P-0053`, `0090012`), `null` stock (`P-0008`), zero stock (`P-0028`), non-`P-` legacy IDs (`0090012`, `0090013`), and inconsistent category names (`"Electrical"` vs `"Electricals"`).

## c. Evaluation Results (`eval/queries.json` — 20 Queries)

- **`CatalogService` plain keyword baseline:** **10 / 20**
  - Failing queries: `armoured cable 6mm`, `TORQMAX`, `wd40`, `elcb`, `hard hat with vents`, `rust loosener can`, `disposable hand protection`, `fluorescent worker jacket`, `spike arrestor for switchboard`, `dynabolt`.
- **Hybrid V1 (Before Tuning):** `w_semantic=0.55`, `w_keyword=0.45`, `dual_semantic_floor=0.45`, `dual_keyword_floor=0.01`, linear partial token overlap, and passing through `CatalogService` description hits (`0.20`): **14 / 20**
  - Failing queries (6): `TORQMAX`, `elcb`, `rust loosener can`, `disposable hand protection`, `fluorescent worker jacket`, `dynabolt`.
- **Hybrid V2 (After Tuning):** `w_semantic=0.70`, `w_keyword=0.30`, `dual_semantic_floor=0.55`, `dual_keyword_floor=0.35`, squared partial token ratio, and dropping noisy `CatalogService` description hits: **17 / 20**
  - Failing queries (3): `TORQMAX` (`P-0042` vs `P-0043` — properly flagged as `needs_clarification` instead of blindly auto-selecting `P-0042`), `rust loosener can` (returned `P-0007` instead of `P-0055`), `dynabolt` (returned `P-0009` instead of `P-0007`).

## d. What Stops `add_to_shortlist` From Using an Invented `product_id`?

Two things stop completely fake IDs, and **one architectural hole remains**:
1. **Runtime catalog check:** `add_to_shortlist` calls `CatalogClient.get_product(product_id)` and catches `ProductNotFound`, so a nonexistent ID like `"P-9999"` fails cleanly.
2. **System prompt + middleware context:** `SYSTEM_PROMPT` instructs the model to pass only IDs returned by `search_products` or `get_product_details`, and `CatalogModelMiddleware` injects `[Live Agent State]` into each model call.
3. **The remaining hole:** Nothing in `add_to_shortlist` verifies that a **real** `product_id` (e.g., `"P-0001"`) was actually returned by `search_products` or `get_product_details` during the current conversation. If the LLM hallucinates or remembers a valid catalog ID from training/prior assumptions without calling search first, `get_product("P-0001")` succeeds and adds it. Closing this completely would require tracking a `seen_product_ids` set in `AgentState` populated by search/details tools and checked in `add_to_shortlist`.

## e. One Thing I Would Improve With More Time

I would add a **domain alias/synonym normalization layer** (or fine-tuned / larger domain embedding model) paired with legacy-stub down-ranking: right now `bge-small-en-v1.5` has no link between the trade name `"dynabolt"` and `"Sleeve-type expansion anchor"` (`P-0007`), or between `"rust loosener can"` and `"WD-40/400ML"` (`P-0055`), and treats the spec-less stub `P-0042` equally with `P-0043` on `"TORQMAX"`.
