# Swipe shopping application checklist

Use this as a planning and delivery checklist. Mark an item complete only when its acceptance condition is met. Remove or adapt items that do not apply to the chosen business model (for example, external checkout versus in-app checkout).

## 1. Product scope and decisions

- [ ] Define the first launch platform(s): web, iOS, Android, or a specific subset.
- [ ] Define launch countries, currencies, languages, and supported delivery regions.
- [ ] Choose the initial product categories and define the category taxonomy.
- [ ] Decide whether the app sells directly, redirects to a retailer, or uses a marketplace/merchant checkout.
- [ ] Decide whether account creation is optional, required before checkout, or required before personalization.
- [ ] Define whether users can make repeat purchases and how purchased products should appear in future feeds.
- [ ] Define the meaning and persistence of a left swipe: hide this exact item for this session, suppress it longer, or allow undo/reconsideration.
- [ ] Define the primary business outcome: completed orders, completed order lines, or another explicit target.
- [ ] Define product-level and category-level purchase attribution windows for recommendation measurement.
- [ ] Write the primary user journeys and acceptance criteria before implementation.

## 2. User journey and interaction design

### App start and category choice

- [ ] Provide a clear first-launch explanation of how swipe-left and swipe-right work.
- [ ] Let the user choose a product category before the recommendation stack loads.
- [ ] Make category switching available without losing the cart or account state.
- [ ] Handle categories with no eligible items by explaining the situation and offering another category or retry.
- [ ] Make loading, offline, timeout, and service-error states understandable and recoverable.
- [ ] Support anonymous browsing if required by the product scope; preserve session/cart state appropriately.

### Product card and swiping

- [ ] Show the product image, name, current price, currency, and key category-specific attributes clearly.
- [ ] Show the selected variant or make variant selection explicit when size/colour/options affect the purchase.
- [ ] Show availability and material delivery information before a user commits to adding an item.
- [ ] Make left and right swipe meanings visually and accessibly discoverable.
- [ ] Provide tap controls for reject and add-to-cart so swiping is not the only interaction method.
- [ ] Confirm right-swipe/add-to-cart feedback without interrupting the feed.
- [ ] Prevent a swipe gesture from accidentally triggering both actions or being interpreted inconsistently across devices.
- [ ] Support undo for an accidental swipe if the product decision allows it.
- [ ] Prevent duplicate additions caused by gesture retries, lag, or repeated taps.
- [ ] Explain the outcome when price or availability changes while the card is on screen.
- [ ] Ensure a rejected product does not immediately reappear in the same stack.
- [ ] Provide a clear way to open product details without losing the current feed position.
- [ ] Decide how the feed behaves when its current candidate stack is exhausted.

### Cart and checkout

- [ ] Keep the cart reachable from the recommendation screen and show an accurate item count.
- [ ] Display cart lines with product, selected variant, quantity, unit price, and line total.
- [ ] Allow users to change quantity, remove an item, and correct a variant before ordering.
- [ ] Revalidate price, stock, variant, and delivery eligibility when opening the cart and again before order placement.
- [ ] Clearly communicate substitutions, unavailable items, changed prices, taxes, shipping, discounts, and final total.
- [ ] Collect only the address and contact information needed to fulfil the order.
- [ ] Make payment method, payment authorization, failure, retry, and cancellation states explicit.
- [ ] Prevent accidental duplicate orders on refresh, retry, or slow network response.
- [ ] Provide an order confirmation with order reference, item details, total, and next steps.
- [ ] Provide access to order history, cancellation/return information, and customer support.
- [ ] Define how the app handles out-of-stock products after cart addition or during checkout.

## 3. Catalogue and merchant data

- [ ] Assign stable IDs to products and purchasable variants/SKUs.
- [ ] Map client-supplied categories to a maintained taxonomy and validate category membership.
- [ ] Define required structured attributes per category, with normalized units and controlled values where possible.
- [ ] Store display name, description, brand, images, and variant-specific attributes.
- [ ] Store price, currency, discount/promotion, and validity period.
- [ ] Store availability by SKU, region, and fulfilment method where relevant.
- [ ] Store delivery estimates and eligibility rules where they affect the buying decision.
- [ ] Define a freshness target for price, inventory, and delivery data.
- [ ] Validate incoming feeds for missing IDs, invalid prices/currencies, missing required attributes, duplicate SKUs, and stale stock.
- [ ] Define behavior for deleted, inactive, recalled, restricted, or merchant-unavailable products.
- [ ] Preserve historical price and availability snapshots for recommendation impressions and order lines.
- [ ] Decide which catalogue quality signals are reliable enough to show or rank on (ratings, review counts, returns, etc.).
- [ ] Define a process for reporting and correcting incorrect product data or images.

## 4. User, event, and order data

- [ ] Use a stable internal user ID and a separate anonymous install/session ID where needed.
- [ ] Define account merge behavior when an anonymous user signs in or creates an account.
- [ ] Store only user profile information required for fulfilment or explicitly chosen personalization.
- [ ] Store explicit optional preferences, such as brands, size, or price range, with a way to edit and remove them.
- [ ] Capture session ID, selected category, session start/end, and event timestamps in UTC.
- [ ] Log a recommendation request/slate ID for each served stack or card request.
- [ ] Log product exposure only when the item was actually rendered; retain position/order and render status.
- [ ] Log the exact product/variant, displayed price, promotion, availability, and key display context for each exposure.
- [ ] Log swipe-left, swipe-right, undo, add-to-cart, remove-from-cart, checkout-start, purchase, cancellation, refund/return, and session-end events distinctly.
- [ ] Link each action to the relevant impression and order line where possible.
- [ ] Make event ingestion idempotent so retries do not duplicate actions, cart lines, or orders.
- [ ] Keep source events append-only; represent corrections and refunds as new events or statuses with history.
- [ ] Link actual purchased variant and paid price to the order line, not merely to the product card.
- [ ] Define retention, deletion, and export behavior for account and behavioral data.

## 5. Recommendation system

### Eligibility and candidate generation

- [ ] Filter candidates by selected category, active status, region, stock, and required purchase constraints before ranking.
- [ ] Define rules for excluding or allowing items already in the cart or previously purchased.
- [ ] Generate candidates from catalogue similarity and user/session preference signals.
- [ ] Include collaborative purchase/interaction signals once sufficient data exists.
- [ ] Include category-level fallback candidates for new and anonymous users.
- [ ] Include a controlled path for new catalogue items that have no interaction history.
- [ ] Ensure a new category can be seeded and measured without relying on unrelated category scores.

### Ranking, learning, and adaptation

- [ ] Define the primary score as calibrated probability of completed purchase within a defined window after exposure.
- [ ] Keep swipe-right/cart-add, checkout, purchase, cancellation, and return as distinct outcomes.
- [ ] Treat a left swipe as negative feedback only for a product that was actually shown/rendered.
- [ ] Treat an unshown item or shown item without an action as unknown/no-action, not as an explicit rejection.
- [ ] Account for delayed purchase labels before marking an exposure as a non-purchase.
- [ ] Update session preferences after each swipe and rerank remaining cards promptly.
- [ ] Ensure a left swipe suppresses the item appropriately without over-penalizing its whole brand/category.
- [ ] Handle returns/cancellations so they reduce misleading positive preference signals where appropriate.
- [ ] Calibrate purchase probabilities and check calibration by category and major user/item segments.
- [ ] Add duplicate and near-duplicate suppression to avoid repetitive consecutive cards.
- [ ] Keep exploration bounded to eligible, plausible products and log each randomized selection probability.
- [ ] Keep serving inventory and price checks current even when recommendation features are cached.
- [ ] Define safe fallback behavior when the model, feature store, or retrieval index is unavailable.
- [ ] Version models, features, training data, and serving policies so outputs can be reproduced and audited.

### Evaluation and monitoring

- [ ] Establish a transparent baseline (for example, in-stock category conversion/popularity plus cold-start coverage).
- [ ] Evaluate with chronological data splits that avoid future information leakage.
- [ ] Track purchase Recall/NDCG at realistic stack depth and purchase probability calibration.
- [ ] Track swipe-right and cart-add as diagnostic metrics, not replacements for purchases.
- [ ] Plan an online randomized experiment before claiming a conversion lift.
- [ ] Define one primary experiment metric and fixed attribution window before the experiment starts.
- [ ] Monitor order conversion, purchase per impression, returns/cancellations, abandonment, and latency.
- [ ] Monitor performance for new/returning users, new/established products, categories, and price bands.
- [ ] Monitor category/catalog coverage and exposure concentration to detect popularity feedback loops.
- [ ] Log policy assignment and item selection propensities where randomized or bandit selection is used.
- [ ] Define rollback thresholds and an owner for model or experiment incidents.

## 6. Backend, integrations, and reliability

- [ ] Define service boundaries for catalogue ingestion, recommendations, events, cart, checkout/orders, and user profile.
- [ ] Define API contracts, validation rules, error codes, pagination, and versioning.
- [ ] Enforce authorization on every user-specific cart, order, and profile request.
- [ ] Use transactional or otherwise concurrency-safe order placement and cart mutation.
- [ ] Recheck stock and price at order placement to prevent stale recommendation data from causing invalid orders.
- [ ] Integrate payment processing without storing raw payment card data unless explicitly required and compliant.
- [ ] Define handling for payment webhooks, duplicate webhook delivery, and out-of-order status updates.
- [ ] Define retries, idempotency keys, timeouts, circuit breakers, and dead-letter handling for integrations.
- [ ] Back up critical catalogue, order, and user data and document restore procedures.
- [ ] Define service availability, latency, and data freshness targets.
- [ ] Add operational dashboards and alerts for feed failures, stale stock, payment failures, event lag, and recommendation errors.
- [ ] Ensure errors and logs do not expose credentials, payment data, or unnecessary personal data.

## 7. Privacy, security, and trust

- [ ] Publish clear privacy and data-use explanations before collecting behavioral personalization data.
- [ ] Provide consent/opt-out controls where required by the selected jurisdictions and product design.
- [ ] Make account deletion and profile-data deletion propagate to derived preference state on a defined schedule.
- [ ] Define encryption in transit and at rest for personal, behavioral, and order data.
- [ ] Apply least-privilege access to production data and secrets.
- [ ] Separate production credentials from development/test credentials.
- [ ] Define data retention and access audit policies for order, session, and recommendation logs.
- [ ] Check applicable consumer, privacy, accessibility, payment, and product safety requirements for launch markets.
- [ ] Explain sponsored placements or merchant promotions if those can influence the displayed order.
- [ ] Provide a route for reporting unsafe, counterfeit, or materially misrepresented products.

## 8. Accessibility, localization, and usability

- [ ] Make all primary actions available without a swipe gesture.
- [ ] Support screen readers with product names, prices, variants, stock state, and action feedback.
- [ ] Make swipe/tap controls operable with keyboard or switch input where applicable.
- [ ] Provide sufficient contrast, scalable text, and non-color-only feedback.
- [ ] Respect reduced-motion settings and avoid motion that blocks interaction.
- [ ] Localize currency, number formats, units, dates, and checkout text for each launch market.
- [ ] Verify translated category names and product attribute labels.
- [ ] Check the interface on supported screen sizes, orientations, and input methods.
- [ ] Keep price and purchase conditions readable and close to the purchase action.

## 9. Quality assurance and acceptance

- [ ] Verify the end-to-end path: launch -> category -> card -> right swipe -> cart -> checkout -> confirmed order.
- [ ] Verify the reject path: left swipe -> next card -> rejected item does not reappear unexpectedly.
- [ ] Verify tap controls, undo, duplicate gesture protection, and network retry behavior.
- [ ] Verify anonymous-to-account transition and cart/session continuity if supported.
- [ ] Verify unavailable items, changed prices, invalid variants, payment failure, and cancelled orders.
- [ ] Verify event logs match actual rendered cards and user actions.
- [ ] Verify purchase/order attribution joins to the correct user, variant, impression, and displayed offer where possible.
- [ ] Verify category filters and stock constraints cannot be bypassed by ranking or cached candidates.
- [ ] Verify accessibility flows with assistive technology and non-swipe interaction.
- [ ] Verify deletion/retention workflows against derived recommendation state and analytics stores.
- [ ] Define release acceptance owners and record unresolved known issues.

## 10. Launch and operations

- [ ] Prepare a staged rollout plan with an internal build, limited cohort, and wider release gates.
- [ ] Seed and validate the initial catalogue before exposing recommendations to users.
- [ ] Confirm payment, fulfilment, return, support, and escalation processes are staffed and documented.
- [ ] Prepare a support workflow for wrong catalogue data, cart errors, missing orders, and recommendation complaints.
- [ ] Publish a baseline and launch dashboard with metric definitions and data owners.
- [ ] Name an owner for recommendation quality, catalogue quality, checkout reliability, and privacy requests.
- [ ] Define feature flags and a way to disable personalization or revert to a fallback feed.
- [ ] Review early usage for empty feeds, repeated products, excessive rejection, cart failures, and checkout abandonment.
- [ ] Schedule a post-launch review using completed purchases and guardrails rather than swipe rate alone.

## Suggested MVP completion gate

- [ ] A user can choose a category, see valid products, reject or add products using swipe and accessible tap controls, review/change the cart, and complete or safely fail checkout.
- [ ] Every displayed item has an impression record with enough context to interpret its subsequent swipe or purchase.
- [ ] Unavailable or stale offers are caught before order placement, and duplicate requests cannot create duplicate orders.
- [ ] Recommendation ranking has a simple baseline, handles users/items with no history, and does not treat unseen items as dislikes.
- [ ] The team can measure completed purchases and key guardrails, roll back personalization, and respond to support/privacy requests.
