# Product recommendation algorithm for swipe shopping

## Recommendation target

The system should order eligible products by the probability that this user will complete a purchase after seeing them, given the category and current session. A swipe right is a strong, immediate signal of intent to add the product to the cart; it is not itself a completed purchase. A swipe left is an explicit rejection of that shown product in that moment. Neither event should be silently treated as a purchase or as evidence about products the user never saw.

The primary prediction target is:

> `P(purchase of item within attribution window | user, item, session context, item was exposed)`

Choose an attribution window to match the normal shopping cycle for the product category, then store it as a versioned configuration. Also predict swipe-right/cart-add and checkout as auxiliary outcomes: they are frequent, earlier signals that help learning while purchases are sparse or delayed. Do not define the main score as a product of independently fitted funnel probabilities unless the funnel is known to be complete; users may buy later or through a different path.

## Data to store

Use stable IDs and append-only interaction/order events. Keep current catalogue state separately from historical snapshots: product prices, stock, and fulfilment options change, and the model must know what the user saw at the time. A product can have purchasable variants (SKU, size, colour, package), so distinguish the product shown from the exact variant added to cart or purchased.

### Catalogue (`product`, `variant`)

Required or strongly recommended fields:

- Stable product ID and variant/SKU ID; active/deleted state; category and subcategory IDs from a maintained taxonomy.
- Display name and description; brand/manufacturer; normalized, category-specific attributes (for example material, dimensions, compatibility, ingredients). Store structured attributes, not only free text.
- Image IDs/URLs and, if available, text/image embeddings or enough source data to generate them. Version derived embeddings.
- Current price, currency, promotions, and price-valid-from/to. Keep price history or an immutable price snapshot on exposure/order events.
- Per-variant availability/stock, sellable region, and fulfilment options or delivery estimate. These must be checked at serving time, not inferred from old purchase data.
- Optional product quality signals available to every user: review count/average, return rate, and freshness timestamp. Avoid using a signal until its coverage and meaning are consistent across products.

Category-specific attributes are essential for matching and filtering: record which attributes apply to each category, with normalized units and explicit missing values. Product feeds should be validated for IDs, category membership, price/currency, stock freshness, and required attributes.

### User and session

Persist a random user ID (or an anonymous install ID before login), account/consent state, and timestamps needed to expire or delete the profile. For personalization, retain derived preference state such as category affinity, preferred price bands, and attribute/brand affinities, with an update timestamp and model version. Keep separately:

- Long-term history summaries or learned user embedding.
- Short-lived session state: selected category, session start, recent exposed item IDs and recent actions in order.
- Optional explicit settings the user provides, such as preferred sizes, brands, or price range.

Do not collect age, gender, precise location, contacts, or other sensitive/personal attributes by default. They are unnecessary for this design. If delivery eligibility depends on geography, store the least precise region needed to determine fulfilment and apply the product's consent/retention rules. A new or anonymous user must be recommendable without any profile.

### Exposure and action events (`recommendation_impression`, `interaction_event`)

Exposure is the denominator for interpreting swipes. Record an impression only when the product was rendered to the user (or record an explicit render result), including:

- Event ID, user/anonymous ID, session ID, UTC timestamp, category, product and variant IDs, screen/stack position, and render status.
- Recommendation request/slate ID, model and feature versions, policy/experiment ID, and the probability/propensity that the serving policy selected this item in this position when known.
- Displayed price, promotion, availability/fulfilment snapshot, and item attributes/variant shown at that moment.

For actions, record an append-only event ID, event type, timestamp, actor/session, associated impression/slate and product/variant IDs where applicable, plus relevant quantity/order ID. Event types should at least distinguish swipe-left, swipe-right, undo, add-to-cart, remove-from-cart, checkout-start, purchase, cancellation, refund/return, and session end/abandonment. Store swipe duration only if product analytics justifies it; it is a noisy attention signal, not a preference label by itself. De-duplicate retries with event IDs and preserve corrections as new events.

### Orders

Store order ID, user ID, order timestamp/status, and line items (variant ID, quantity, actual paid unit price/currency, discount, cancellation/return/refund state and timestamps). Link each purchased line to the recommendation impression/cart path when possible. A later purchase must be joined back to the exposure for training and attribution, without overwriting the original swipe event.

## Proposed theoretical algorithm

Use a **hybrid, two-stage, sequential purchase ranker with cautious contextual exploration**. It combines catalogue content (works for new items), collaborative signals (learns from other users), fast within-session feedback (adapts to swipes), and a purchase outcome model (optimizes the business goal). Candidate generation followed by ranking is a standard scalable recommendation design [Google's candidate-generation overview](https://developers.google.com/machine-learning/recommendation/overview/candidate-generation).

### 1. Build the eligible candidate set

For each swipe request, start with active, in-stock items in the user's selected category and region. Apply hard constraints first: unavailable products, disallowed variants, previously purchased items when repeat purchase is inappropriate, and products already in the current cart should be filtered or handled by an explicit repeat-purchase rule. Do not let a learned score override these constraints.

Retrieve a few thousand candidates (or all items in small catalogues) from a union of:

1. Products similar in structured/text/image attributes to the user's positive history and recent right-swipes (content retrieval).
2. Products preferred by users with similar interaction/purchase patterns, plus items frequently bought with this user's purchases (collaborative retrieval).
3. Strong category-wide products and recently added products as cold-start and discovery candidates.

Content and collaborative item/user embeddings can be blended. Content features make a newly listed product rankable before it has interactions; collaborative factors become more useful as event volume grows. Do not use global popularity as the sole fallback, since that produces the same feed for everyone.

### 2. Maintain two preference timescales

Represent user `u` as a long-term preference vector `p_u` and a session state `h_u,t`. `p_u` summarizes purchases, returns, and older interaction history. `h_u,t` is updated after each impression/action and emphasizes the currently selected category and recent actions. A simple theoretical session update is a recency-weighted sum of item embeddings:

`h_u,t = normalize(sum_j decay^(age_j) * action_weight_j * item_embedding_j)`

Use a larger positive weight for a completed purchase than add-to-cart or right-swipe; use a negative weight for a left-swipe, while capping the effect of any single event. Returns/cancellations should reduce confidence in the original positive signal. Example initial relative weights for a heuristic warm start are purchase `+5`, right-swipe/add-to-cart `+2`, exposed left-swipe `-1`, and unexposed `0`; calibrate these on actual purchase outcomes rather than treating them as universal constants. The model should distinguish explicit left-swipes from no action and from unobserved items. A left-swipe may mean “not now” or a price/variant mismatch, so it is weaker evidence about general taste than a purchase is.

The current MVP implements this as a compact, incrementally updated feature profile rather than learned embeddings. It stores capped brand, category, and normalized attribute weights per anonymous user, plus positive-action price means by category. Each session keeps at most 50 action summaries; the online session features decay with a six-hour half-life. Undo events reverse the target event's profile contribution. These initial weights and decay are heuristic and should be calibrated against purchase outcomes.

For a candidate item `i` and context `x` (category, session state, price relative to the user's historical price band, promotion, current fulfilment, and recency), calculate a feature vector using `p_u`, `h_u,t`, item features, and collaborative embeddings.

### 3. Rank for purchase probability

Fit a calibrated prediction model `q(u,i,x)` for purchase within the configured window after a valid exposure. A gradient-boosted ranking/classification model is a practical first ranker; a neural ranker can replace it once there is enough data. A two-tower embedding score can also contribute to retrieval. Train auxiliary heads for right-swipe/cart-add and checkout so the model can learn from earlier outcomes while purchase labels mature.

Training data should contain:

- Positive purchase labels linked to eligible exposures, with purchase time and final order status.
- Cart-add/right-swipe and checkout labels as separate tasks, not substituted for purchases.
- Explicit left-swipe labels only for items actually shown and rendered. Keep “shown with no action” separate from reject.
- No negative labels for catalogue items that were never exposed. These are unknown, not disliked.
- Time-based splits and delayed-label handling, so recent impressions are not prematurely marked as non-purchases.

Pairwise ranking losses such as Bayesian Personalized Ranking are suitable for learning preferences from implicit interactions, but missing interactions must not be interpreted as explicit dislike [Rendle et al., BPR](https://proceedings.mlr.press/r7/rendle09a.html). For this product, the purchase target and exposure logs should govern how such a loss is sampled and weighted.

The rank score is `q(u,i,x)`, calibrated to an estimated purchase probability, optionally adjusted by a small, bounded novelty/exploration term. When the commercial objective is strictly purchase likelihood, do not multiply by margin or paid promotion; those change the objective. Business constraints such as minimum stock or quality can be hard filters or separate guardrails.

### 4. Adapt after every swipe and diversify the next items

After a left or right swipe, update `h_u,t` immediately and rerank the remaining candidates in the chosen category. A right-swipe should remove that product from the stack and update the user's short-term positive signal; the cart service remains the source of truth for cart contents. A left-swipe should suppress the exact product/variant for the current session and lower scores for very similar items, with a limited penalty that can decay over time. Do not hide an entire brand or category from one rejection.

Before showing the next card, apply a sequential reranker that avoids near-duplicate products or repeated variants/brands in a short run. One simple rule is to select the highest `q` item minus a similarity penalty to the last few shown items. Keep diversity a modest UX constraint, not a substitute for purchase likelihood; measure whether it improves purchases and session continuation.

### 5. Explore only among plausible, safe candidates

With little user history or new products, add controlled exploration to learn preferences and item quality. A contextual bandit (for example, Thompson sampling over the purchase reward model) can choose among eligible candidates with similar predicted purchase probability, while reserving most impressions for strong known candidates. Exclude out-of-stock or low-quality items and keep exploration bounded by a purchase-probability floor. Record the selection probability and model version for every randomized decision. Contextual bandits explicitly address the tradeoff between using known preferences and gathering information [Li et al., contextual bandits for news recommendation](https://dl.acm.org/doi/10.1145/1772690.1772758).

The app's swipe order itself creates exposure and position bias: users cannot reject products they did not see. Logging impressions and assignment propensities is therefore important for interpreting behavior and for counterfactual offline evaluation; feedback is dependent on prior exposure [NeurIPS work on counterfactual recommendation evaluation](https://proceedings.neurips.cc/paper/2020/hash/9cd013fe250ebffc853b386569ab18c0-Abstract.html). Do not claim unbiased offline performance from ordinary historical swipes alone.

## Cold start

- **New user:** ask for a category as the product already does. Start with category-level purchases/conversion and product quality, with a small amount of safe exploration. Update the session vector after each swipe. Offer optional price/brand preferences rather than requiring a profile questionnaire.
- **New product:** use category, structured attributes, text/image features, price, and availability for content retrieval and ranking. Do not wait for purchase history. Allow limited exploration only after catalogue validation.
- **New category:** use a category taxonomy and attributes to establish baselines, then gather that category's own exposure-to-purchase data. Avoid transferring raw score calibration across unrelated categories.

## Database and serving outline

Minimum logical entities: `users`, `user_preference_state`, `categories`, `products`, `variants`, `inventory/offer_snapshots`, `recommendation_requests`, `impressions`, `interaction_events`, `orders`, `order_lines`, and `model/policy_versions`. These can be normalized relational tables plus an event store; the serving feature store or vector index is derived and rebuildable from source records.

At request time: get eligible inventory -> retrieve hybrid candidates -> calculate user/session/item features -> predict calibrated purchase probabilities -> apply deduplication/diversity and bounded exploration -> return one card -> log the request and actual rendered exposure -> update session state on action. Use idempotent event ingestion and real-time cart/inventory checks so a stale model cannot add an unavailable variant.

## Evaluation and rollout

Offline, use chronological train/validation/test splits and only information available at each prediction timestamp. Measure purchase Recall/NDCG at the number of cards a user typically sees, purchase probability calibration (log loss/Brier score), and performance by category, new/returning user, new/established item, and price band. Include swipe-right and cart-add as diagnostic metrics, not the primary success measure. If propensities were logged and there is adequate overlap, use inverse-propensity or doubly robust estimates as additional evidence; they cannot fix missing or unsupported exposures automatically.

Online, run a randomized A/B comparison against a simple baseline (for example, in-stock category conversion/popularity with some exploration). Primary metric: completed purchase conversion per eligible recommendation session or per randomized user, with a fixed attribution window and deduplicated orders. Track purchase per impression, revenue, cancellations/returns, cart abandonment, session abandonment, swipe rate, catalog coverage, and latency as diagnostics/guardrails. Run long enough for delayed purchases and report uncertainty; do not choose a winner on swipe-right rate alone. Monitor product/category exposure concentration so a feedback loop does not starve less popular but relevant items.

## Assumptions and open decisions

The design assumes a product catalogue with usable category-specific attributes, inventory/offer freshness, and a way to connect eventual order lines to users or anonymous sessions. It assumes repeat purchases can be handled by category-specific rules and that users may continue shopping after swiping. Before implementation, agree on the purchase attribution window, meaning of swipe-left (session-only vs longer suppression), product/variant granularity, privacy/retention policy, and whether the business optimizes purchase count or another commercial value. Those choices change labels and evaluation, not the basic architecture.

## References

- Google, [Recommendation systems: candidate generation](https://developers.google.com/machine-learning/recommendation/overview/candidate-generation).
- Rendle et al., [BPR: Bayesian Personalized Ranking from Implicit Feedback](https://proceedings.mlr.press/r7/rendle09a.html), UAI 2009.
- Li et al., [A Contextual-Bandit Approach to Personalized News Article Recommendation](https://dl.acm.org/doi/10.1145/1772690.1772758), WWW 2010.
- Schnabel et al., [Recommendations as Treatments: Debiasing Learning and Evaluation](https://www.cs.cornell.edu/~schnabts/downloads/schnabel2016debias.pdf), ICML 2016.
- Saito et al., [Doubly Robust Estimator for Ranking Metrics with Post-Click Conversions](https://usaito.github.io/files/RecSys2020_DRMetric.pdf), RecSys 2020.
- Wang et al., [Adversarial Counterfactual Learning and Evaluation for Recommender System](https://proceedings.neurips.cc/paper/2020/hash/9cd013fe250ebffc853b386569ab18c0-Abstract.html), NeurIPS 2020.
