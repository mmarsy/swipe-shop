# Runtime algorithms for low-latency recommendations

## Goal and design rules

Keep the swipe animation and next-card transition local to the phone. Fetch product data in batches, calculate most item features before a user asks for them, keep only a compact preference summary online, and make live price/stock/order checks authoritative. A recommendation request must never wait for the user profile's full history or score the entire catalogue from scratch.

Use a two-stage serving path:

1. **Retrieve** a bounded pool of eligible item IDs from a category index or cached/precomputed candidate pool.
2. **Rank** that small pool using the current user summary, recent session actions, and request context, then return a short card batch.

This keeps per-request work proportional to a bounded candidate pool, rather than to all catalogue items or all historical user actions. It follows common retrieval-then-ranking serving designs; the batch size and candidate pool size should be tuned from measurements.

## Runtime targets to start with

Treat these as initial product targets to validate on representative devices and traffic, not guarantees:

- Swipe/next-card animation starts immediately and never waits on the network.
- Keep animation work within the device's frame budget; Flutter targets a frame every 16.7 ms at 60 Hz and 8.3 ms at 120 Hz. Profile on lower-end devices as well as an emulator. [Flutter performance profiling](https://docs.flutter.dev/perf/ui-performance)
- Feed response: establish a P95 service target such as 250 ms for an already-warm request, then refine after measuring mobile network latency and provider performance.
- Prefetch the next feed batch before the visible stack falls below a small threshold (for example, 3 cards).
- Make cart mutations optimistic in the UI, but serialize/confirm them with the server before checkout.
- Do not use stale cached price or inventory as final checkout truth.

Measure separately: client time to first usable card, API P50/P95/P99, database query time, cache hit rate, image load time, swipe-frame misses, recommendation fallback rate, cart mutation time, and stale-offer rejection rate.

## Request and interaction algorithms

### A. Category selection -> first batch

Return a small ranked batch plus a continuation token. The app can show a category-wide warm-start slate immediately while personalized user state is loaded in the same request or from cache; avoid a separate blocking profile call.

```text
get_first_batch(user_id, session_id, category_id, region, batch_size):
    context = read_compact_user_state(user_id)         # one cache read; DB fallback is batched
    recent = read_recent_session_actions(session_id)   # small bounded list, or empty
    pool = retrieve_candidates(category_id, region, context, limit=POOL_SIZE)
    eligible = bulk_check_active_variant_offer(pool)   # one batched read, not one read per item
    ranked = lightweight_rank(eligible, context, recent)
    slate = diversify_and_take(ranked, batch_size)
    save_feed_snapshot(session_id, slate, continuation_pool, model_version)
    return cards(slate) + opaque_cursor
```

**Candidate retrieval choices by catalogue size:**

- **Small catalogue / MVP:** one indexed SQL query filters category, active status, region, and availability, orders by a precomputed category score, and applies `LIMIT`. Rank the returned rows in application memory.
- **Growing catalogue:** union a few bounded sources: top category items, items near the long-term preference vector, items related to recent positive actions, and a small new-item pool. Deduplicate IDs and cap each source before the online ranker.
- **Large catalogue / measured need:** precompute item embeddings and candidate pools offline; use a vector or ANN index for personalized retrieval, then fetch metadata for only the returned IDs. Do not introduce a separate vector database until SQL or a simpler index no longer meets measured latency/recall needs.

Never query and serialize the entire category catalogue for the phone. The client needs card payloads for a short near-future stack, not all available products.

### B. Batch ranking

For each retrieved product `i`, compute a cheap online score from precomputed item features and compact current user/session state:

```text
score(i) = purchase_ranker(
    user_long_term_vector,
    session_vector,
    item_vector_and_category_attributes,
    price_band_features,
    request_context
)
```

Update the session vector incrementally after actions. Do not reload and aggregate the entire history for every swipe. A bounded recency summary is sufficient for the online path; full events remain in the durable event store for training and analysis.

Apply hard eligibility rules before returning each card. Use a sequential rerank penalty to avoid near-duplicate products in one batch. Keep the online ranker bounded and deterministic for a given feed snapshot, except for explicitly logged exploration.

### C. Swipe and feed refill

The phone should animate and advance first. It should then queue the event and request more recommendations in the background if the stack is low.

```text
on_swipe(action, shown_item):
    animate_and_advance_locally()
    update_local_session_summary(action, shown_item)
    append_event_to_durable_outbox(event_id, impression_id, action, shown_item)
    if action == RIGHT:
        optimistically_mark_cart_pending(shown_item)
        enqueue_idempotent_cart_mutation(event_id, shown_item)
    if remaining_cards <= REFILL_THRESHOLD:
        asynchronously_refill(session_id, category_id, recent_action_delta, cursor)
```

The refill endpoint should take a session ID, opaque feed cursor, and only the recent actions since the prior batch. The backend applies those deltas to cached session state, reranks the remaining bounded candidate pool, removes already exposed/rejected IDs as appropriate, and returns the next small batch. This avoids resending the full history and avoids serving a stale fixed ranking after every swipe.

If the refill request fails, continue with already fetched eligible cards and retry with backoff. If no cards remain, show a clear retry/empty state. Do not block a swipe animation on feed refill.

### D. Cart mutations and checkout

Right-swipe can update the visible cart count optimistically, but cart writes need idempotency and authoritative price/stock checks. The phone should not assume an asynchronous write succeeded permanently.

```text
add_to_cart(user, event_id, variant_id, quantity):
    begin transaction
    if event_id already applied: return prior result
    read current sellable variant and offer/stock
    if unavailable: return specific conflict; do not add
    upsert cart line and current quoted price snapshot
    persist idempotency result
    commit
    return canonical cart line and current offer
```

Before checkout, flush pending cart mutations and recalculate totals from authoritative offers. Revalidate each variant, stock, price, discounts, shipping, and region inside the order-placement path. A stale recommendation or cache entry must not produce an invalid order.

### E. Exposure/action ingestion

Avoid one blocking round trip per swipe. Assign event IDs on the client and append events to a small durable local outbox. Send impression/action events in batches (for example, every few events, on app background, and before checkout). Retry with the same IDs; server ingestion must deduplicate. The app should record rendered exposure separately from fetched cards so preloaded-but-never-seen items are not treated as viewed.

Cart, payment, and order writes are not analytics events: their source-of-truth path must be durable and synchronous enough to return success/failure. An outbox/queue can fan the committed order event out to analytics and model-training pipelines after the transaction.

## Reduce database reads

### Read model and data layout

- Keep current product/variant/offer data in normalized source tables and expose a compact recommendation read model containing fields needed to draw a card.
- Precompute stable product features and item embeddings offline. Recompute when the product/attribute source version changes, not for each request.
- Keep long-term user preference state as a compact aggregate (vector/feature summary, update timestamp, model version). Update it incrementally from durable events or periodic jobs.
- Keep only the last bounded number of session actions in the low-latency session store. Persist the full event stream separately. The current MVP stores 50 action summaries in session JSON and incrementally updates long-term profile aggregates when profile-relevant events are accepted.
- Keep volatile offer/inventory data separate from static product descriptions/images so static item caches do not churn on every stock update.
- Return image URLs and appropriately sized thumbnails; do not send image binaries through the recommendation API.

### Query rules

- Fetch the candidate card fields using one batched query or a small fixed number of queries. Avoid N+1 queries such as one product, one variant, and one inventory lookup for each card.
- Use keyset/opaque cursors rather than large SQL `OFFSET`s for deep feed continuation.
- Request only fields needed by the card and near-term details; load long descriptions/reviews on the detail screen.
- Batch `WHERE id IN (...)` reads and preserve candidate order in application code.
- Use database connection pooling and bounded query timeouts; do not create a new database connection for each item.
- Build indexes around measured filters/sorts. A likely starting point is a composite index beginning with equality filters such as category and region, followed by active/ranking order columns. Confirm with real query plans; PostgreSQL multicolumn indexes are most efficient when leading columns match the query's constraints. [PostgreSQL multicolumn indexes](https://www.postgresql.org/docs/current/indexes-multicolumn.html)
- Add indexes for direct variant/SKU lookup, cart lines by user, and event idempotency keys. Avoid indexing every field: indexes add storage and write cost.
- Use `EXPLAIN (ANALYZE, BUFFERS)` against representative catalogue sizes and query parameters before changing index layout.
- Partition high-volume immutable event tables by time only when table size/query patterns justify it; partitioning adds operational complexity.

## Cache plan

Caching reduces repeat reads but can return stale product data. Use different policies for stable, personal, and volatile information.

| Data | Cache strategy | Correctness rule |
|---|---|---|
| Product title, category attributes, image thumbnail URLs | CDN/client image cache and server cache keyed by product version | Invalidate/version when catalogue content changes. |
| Item embeddings and category candidate lists | Precomputed service cache, keyed by catalogue/model version and category | Rebuild asynchronously; keep a known-good prior version during rebuild. |
| User long-term preference summary | Redis or process cache keyed by user and summary version | Update/invalidate after material profile/order changes; never cache full event history. |
| Short session state and feed snapshot | Session cache keyed by session ID with bounded TTL | Persist the cursor/snapshot version; expire abandoned sessions safely. |
| Price, inventory, delivery eligibility | Short-lived cache only if its staleness bound is acceptable; event-driven invalidation when available | Recheck authoritatively on cart mutation and checkout. |
| Cart | Backend durable source of truth; optionally cache a read projection | Writes are idempotent and serialized; checkout reads canonical state. |

Use cache-aside for read-heavy records: cache hit returns the compact object; cache miss does one database read, stores the result with a bounded TTL, then returns. On source writes, invalidate or version keys. Add request coalescing/early refresh and TTL jitter for popular keys to prevent many simultaneous misses from stampeding the database. Redis documents cache-aside with TTLs and invalidation as a common approach for read-heavy data. [Redis cache-aside](https://redis.io/docs/latest/develop/use-cases/cache-aside/)

Do not introduce Redis just to cache every endpoint on day one. Start with process/client caches where safe and PostgreSQL indexes. Add Redis when measurements show repeated database reads or cross-instance session/cache coordination are a problem.

## Client algorithms for perceived speed

- Fetch the first short card batch as soon as the category is selected; do not wait for large images or long product descriptions.
- Render a lightweight placeholder with known dimensions, then load the image. Prefetch the next card's thumbnail while the current card is visible; cap concurrent image downloads and memory use.
- Keep current and next card widgets mounted when practical, but avoid rebuilding the whole stack on every animation tick.
- Keep swipe physics/animation local and move only large parsing, image processing, or list transformations off the UI isolate if profiling shows jank. Flutter recommends isolates for large computations that block frames, not as a default for all work. [Flutter isolates](https://docs.flutter.dev/perf/isolates)
- Avoid expensive opacity/clipping effects in animated cards; profile the actual card animation with Flutter DevTools and test on lower-end devices. [Flutter performance best practices](https://docs.flutter.dev/perf/best-practices)
- Use a small in-memory card cache and optionally a disk image cache; do not persist a huge catalogue on the device.
- Keep auth credentials in platform-secure storage. The local outbox should contain only the minimal event/cart operation payload needed for retry.
- Use request cancellation and generation IDs when users switch categories quickly, so late responses from the previous category are discarded.

## Failure and consistency behavior

- **Model unavailable:** return a cached/precomputed category candidate list and apply hard filters; log fallback use.
- **Cache unavailable:** query indexed database reads with strict result limits; degrade ranking sophistication before returning no feed.
- **Database unavailable:** serve only a bounded cached feed if offer freshness is still acceptable; disable cart confirmation/checkout writes rather than pretending they succeeded.
- **Stale price/stock:** show refreshed values or an actionable conflict; never silently charge a stale price.
- **Duplicate/retried event:** deduplicate by client event ID; return the original result for idempotent cart operations.
- **Out-of-order swipe events:** use server timestamps plus sequence numbers per session; apply session deltas in order or rebuild from the latest bounded event sequence.
- **Category switch during fetch:** discard old-generation results and keep cart state independent from feed state.
- **Partial image failure:** keep the card layout stable, show a fallback image, and let the user act on text/price.

## Suggested initial implementation

1. Begin with a bounded SQL candidate query by category/region and a simple in-memory ranker; do not add ANN/vector infrastructure yet.
2. Batch-load card fields and current offers; record query counts so N+1 regressions are visible.
3. Keep user/session summaries in memory or PostgreSQL initially; add Redis only when measured concurrency or repeated reads justify it.
4. Return 8-12 cards per request as a starting point, with a cursor and session snapshot. Tune batch size and refill threshold from latency, abandonment, and memory measurements.
5. Cache product images through a CDN and prefetch the next one or two card thumbnails.
6. Make swipe transitions local; batch impression/action events; make cart/order commands idempotent and authoritative.
7. Profile release-mode builds on physical Android and iOS devices. Use real production-like catalogue sizes and network conditions.
8. Add precomputed candidate lists, Redis, ANN retrieval, background queues, or model serving only when dashboards identify a bottleneck they solve.

## References

- Flutter, [UI performance profiling](https://docs.flutter.dev/perf/ui-performance), [performance best practices](https://docs.flutter.dev/perf/best-practices), and [isolates](https://docs.flutter.dev/perf/isolates).
- PostgreSQL, [multicolumn indexes](https://www.postgresql.org/docs/current/indexes-multicolumn.html) and [index overview](https://www.postgresql.org/docs/current/indexes.html).
- Redis, [cache-aside pattern](https://redis.io/docs/latest/develop/use-cases/cache-aside/).
