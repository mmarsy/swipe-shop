# SwipeShop MVP

A local, end-to-end Python prototype for the recommendation app described in `docs/`. It imports public Vinted Poland catalogue cards, stores current offers and price snapshots, serves a personalized swipe feed, records rendered impressions and idempotent actions, and provides a cart with outbound Vinted checkout handoff.

## Install and run

Python 3.11 or newer is required. In PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
```

Start the API in one terminal:

```powershell
swipe-shop-api
```

Open the swipe client at `http://127.0.0.1:8000/`. Drag or swipe a listing left to pass and right to save it; the accessible **Pass** and **Add to cart** buttons and left/right arrow keys do the same. Press `U` or **Undo last swipe** to reverse the latest action. The client includes category/preferences, catalogue import, cart, and external Vinted handoff.

The Streamlit catalogue inspector is also available in a second terminal:

```powershell
streamlit run vinted_scraper/web.py
```

The API's OpenAPI page is `/docs`. The Vinted-only terminal command remains available:

```powershell
vinted-scrape "kurtka adidas" --limit 10 --json offers.json
```

The scraper follows successive public catalogue pages until it reaches the requested limit, up to 500 offers. The CLI defaults to 100 offers; use `--limit` to set a smaller or larger cap.

Use `vinted-scrape "kurtka adidas" --unbounded` to keep paging and commit each page to the configured database. This ignores `--limit` and stops when fetching fails or a page has no new offers. Set `DATABASE_URL` to choose the database; otherwise it uses the local SQLite database.

Use the general `scrape` command to search Vinted and eBay Poland, saving each provider page to the database as soon as it arrives:

```powershell
scrape "kurtka adidas" --limit 100
```

Vinted is available without credentials. eBay's official Browse API requires developer application credentials; set `EBAY_CLIENT_ID` and `EBAY_CLIENT_SECRET` in PowerShell to enable it. `--source vinted` or `--source ebay` selects one source, and an eBay search URL can be supplied with `--url`. The `--limit` cap applies per marketplace. `--unbounded` keeps paging each selected source and commits page by page. `--json` also writes a bounded run's records to JSON after collection; records are still saved as pages arrive.

See [marketplace source support](docs/marketplace_sources.md) for access requirements and sources that are not enabled.

The default database is local SQLite at `vinted_catalogue.sqlite3`. Set `DATABASE_URL` to a PostgreSQL SQLAlchemy URL to use PostgreSQL, for example:

```powershell
$env:DATABASE_URL = "postgresql+psycopg://user:password@localhost:5432/swipe_shop"
swipe-shop-api
```

## API flow

1. `POST /catalog/import` scrapes a query or `/catalog` URL and upserts normalized offers. Each import appends an immutable price/availability snapshot.
2. `POST /sessions` creates an anonymous shopping session. `GET /catalog/categories` returns the imported category buckets.
3. `POST /feed` returns a short ranked slate and creates unrendered impression records. The client calls `POST /impressions/{id}/rendered` only when it displays a card.
4. `POST /events` records an action against its rendered impression. Event IDs are idempotency keys; left swipes suppress the exact item for the session, while right swipes add the unique listing to the cart.
5. `GET /cart/{anonymous_id}` reads the cart; `DELETE /cart/{anonymous_id}/{offer_id}?session_id=...` removes a listing.
6. `POST /checkout/{anonymous_id}` records an outbound handoff and returns Vinted listing links. It does not place an order or take payment.

Other useful endpoints include `GET /catalog/offers`, `GET /catalog/offers/{id}/price-history`, `GET /metrics/summary`, and `GET /health`.

## Recommendation behavior and data limits

The first ranker is a versioned, deterministic content/session baseline. It filters category, fresh imports, price ceiling, and optional size; updates brand/attribute/price preferences from purchases, right swipes, and explicit passes; suppresses passed and carted listings; smooths a category purchase estimate; and applies a small brand diversity rule. Its probability is an estimate, not a trained or calibrated production purchase model. Purchase labels can only be reported after a Vinted handoff and are not independently verified. Swipe and cart events remain separate diagnostics.

Vinted listings are unique second-hand offers, so cart quantity is one and there is no SKU inventory assertion. Public listing cards do not establish current stock: availability stays `unknown`, the app warns users, and every handoff opens Vinted so the user can check live price, shipping, availability, and total. Vinted fees are not mixed into the seller price. Imported data is a snapshot, not an authoritative product feed.

The prototype accepts anonymous IDs without authentication for local use. Add account authentication, authorization, migrations, retention/deletion policies, backups, monitoring, and a production privacy/security review before exposing it beyond a trusted local environment. Use low request volume and comply with Vinted's current terms and applicable policies.
