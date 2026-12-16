# SwipeShop MVP

A local shopping prototype with marketplace offer imports, a personalized swipe feed, saved items, and outbound checkout handoff. Offers are normalized into a provider independent catalogue with price snapshots.

## Install and run

Python 3.11 or newer is required. In PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
```

Start the API:

```powershell
swipe-shop-api
```

Open the swipe client at `http://127.0.0.1:8000/`. The Streamlit catalogue inspector can also run in a second terminal:

```powershell
python -m streamlit run src/swipe_shop/web.py
```

The API's OpenAPI page is `/docs`. Import offers from all configured sources:

```powershell
$env:EBAY_CLIENT_ID = "your-client-id"
$env:EBAY_CLIENT_SECRET = "your-client-secret"
swipe-shop-import "adidas jacket" --limit 100
swipe-shop-import "kurtka adidas" --source vinted --limit 100
```

Vinted's public Poland catalogue and eBay's official Browse API are supported. eBay requires developer application credentials; when they are missing, eBay is skipped while other selected sources continue. Use `--source vinted` or `--source ebay` to select one provider. `--url` accepts a catalogue or search URL for its matching provider. `--limit` applies per provider and is capped at 500. `--unbounded` keeps paging and commits each page as it arrives. A bounded run can also write normalized records with `--json`. The same source selection is available in the web client.

Put credentials in a root `.env` file; `python-dotenv` loads it automatically, and `.env` is ignored by Git:

```dotenv
# Optional; needed only for eBay imports.
EBAY_CLIENT_ID=your-client-id
EBAY_CLIENT_SECRET=your-client-secret
# Optional; defaults to local SQLite.
# DATABASE_URL=postgresql+psycopg://user:password@localhost:5432/swipe_shop
```

The default database is local SQLite at `swipe_shop.sqlite3`. Set `DATABASE_URL` to use another SQLAlchemy database URL, for example:

```powershell
$env:DATABASE_URL = "postgresql+psycopg://user:password@localhost:5432/swipe_shop"
swipe-shop-api
```

See [marketplace source support](docs/marketplace_sources.md) for provider configuration.

## API flow

1. `POST /catalog/import` imports offers from a query or supported search URL. Each import appends an immutable price and availability snapshot.
2. `POST /sessions` creates an anonymous shopping session. `GET /catalog/categories` returns the imported category buckets.
3. `POST /feed` returns a short ranked slate and creates unrendered impression records. The client calls `POST /impressions/{id}/rendered` only when it displays a card.
4. `POST /events` records an action against its rendered impression. Event IDs are idempotency keys; left swipes suppress the exact item for the session, while right swipes add the unique listing to the cart.
5. `GET /cart/{anonymous_id}` reads the cart; `DELETE /cart/{anonymous_id}/{offer_id}?session_id=...` removes a listing.
6. `POST /checkout/{anonymous_id}` records an outbound handoff and returns marketplace listing links. It does not place an order or take payment.

Other useful endpoints include `GET /catalog/offers`, `GET /catalog/offers/{id}/price-history`, `GET /profile/{anonymous_id}`, `GET /metrics/summary`, and `GET /health`. The profile endpoint returns the anonymous user's derived category, brand, attribute, and price preferences.

## Recommendation behavior and data limits

The first ranker is a versioned, deterministic content/session baseline. It filters category, fresh imports, price ceiling, and optional size; updates brand, attribute, and price preferences from purchases, right swipes, and explicit passes; suppresses passed and carted listings; smooths a category purchase estimate; and applies a small brand diversity rule. Its probability is an estimate, not a trained or calibrated production purchase model. Purchase labels depend on downstream order attribution and are not independently verified. Swipe and cart events remain separate diagnostics.

Availability from imported listing cards is unconfirmed. The app warns users and links out so they can check live price, shipping, availability, and total. Imported data is a snapshot, not an authoritative product feed.

The prototype accepts anonymous IDs without authentication for local use. Add account authentication, authorization, migrations, retention/deletion policies, backups, monitoring, and a production privacy/security review before exposing it beyond a trusted local environment.
