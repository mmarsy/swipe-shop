from __future__ import annotations

import json
from uuid import uuid4

import httpx
import streamlit as st


st.set_page_config(page_title="SwipeShop", page_icon="🛍️", layout="wide")
st.title("SwipeShop")
st.caption("A local shopping demo powered by public marketplace listings.")

api_url = st.sidebar.text_input("Backend API", "http://127.0.0.1:8000").rstrip("/")
timeout = httpx.Timeout(45.0, connect=5.0)
if "anonymous_id" not in st.session_state:
    st.session_state.anonymous_id = str(uuid4())
if "session_id" not in st.session_state:
    st.session_state.session_id = None
if "feed" not in st.session_state:
    st.session_state.feed = None
if "card_index" not in st.session_state:
    st.session_state.card_index = 0
if "rendered_ids" not in st.session_state:
    st.session_state.rendered_ids = set()
if "last_event_id" not in st.session_state:
    st.session_state.last_event_id = None


def api(method: str, path: str, **kwargs):
    try:
        response = httpx.request(method, f"{api_url}{path}", timeout=timeout, **kwargs)
        if response.is_error:
            try:
                detail = response.json().get("detail", response.text)
            except Exception:
                detail = response.text
            st.error(f"API {response.status_code}: {detail}")
            return None
        return response.json()
    except httpx.HTTPError as exc:
        st.error(f"Cannot reach backend at {api_url}. Start it with `swipe-shop-api`. ({exc})")
        return None


health = api("GET", "/health")
if health:
    st.sidebar.success("Backend connected")
else:
    st.sidebar.warning("Backend is not running")

categories_payload = api("GET", "/catalog/categories") if health else []
categories = [row["name"] for row in (categories_payload or [])]
catalog_tab, shop_tab, cart_tab, metrics_tab = st.tabs(["Import & catalogue", "Swipe feed", "Cart & checkout", "Diagnostics"])

with catalog_tab:
    st.subheader("Import marketplace offers")
    with st.form("import_catalog"):
        source = st.selectbox("Marketplace", ["all", "vinted", "ebay"], format_func={"all": "All configured sources", "vinted": "Vinted", "ebay": "eBay"}.get)
        query = st.text_input("Search words", placeholder="e.g. kurtka adidas")
        catalog_url = st.text_input("Optional marketplace URL", placeholder="Vinted catalogue URL or eBay search URL")
        limit = st.slider("Offers to fetch", 1, 100, 30)
        import_clicked = st.form_submit_button("Scrape and import")
    if import_clicked and health:
        result = api("POST", "/catalog/import", json={"query": query, "search_url": catalog_url or None, "source": source, "limit": limit})
        if result:
            st.success(f"Imported {result['imported']} offers. Repeated imports refresh current data and retain price snapshots.")
            categories_payload = result.get("categories", [])
            categories = [row["name"] for row in categories_payload]
    if categories and health:
        st.markdown("#### Stored catalogue")
        selected_category = st.selectbox("Category", categories, key="catalog_category")
        offers = api("GET", "/catalog/offers", params={"category": selected_category, "limit": 30}) or []
        if offers:
            st.dataframe(
                [{"title": o["title"], "brand": o["brand"], "price": f"{o['price_amount']} {o['currency']}", "condition": o["attributes"].get("condition"), "size": o["attributes"].get("size"), "availability": o["availability"], "id": o["id"]} for o in offers],
                use_container_width=True,
                hide_index=True,
            )
            st.download_button("Download catalogue JSON", data=json.dumps(offers, ensure_ascii=False, indent=2), file_name="swipe-shop-catalogue.json", mime="application/json")
    elif health:
        st.info("Import a search or category to seed the catalogue.")

with shop_tab:
    st.subheader("Pick a category and browse")
    if not categories:
        st.info("Import offers first in the Import & catalogue tab.")
    elif health:
        with st.form("preferences"):
            category = st.selectbox("Category", categories, key="shop_category")
            maximum = st.number_input("Maximum seller price (PLN, 0 means no limit)", min_value=0.0, value=0.0, step=10.0)
            size = st.text_input("Size preference (optional, e.g. M)")
            brands = st.text_input("Preferred brands (comma separated)")
            start = st.form_submit_button("Start a fresh session")
        if start:
            created = api("POST", "/sessions", json={"anonymous_id": st.session_state.anonymous_id, "category": category})
            if created:
                st.session_state.session_id = created["id"]
                st.session_state.feed = None
                st.session_state.card_index = 0
                st.session_state.rendered_ids = set()
                st.session_state.last_event_id = None
                st.success("Session ready. Use the buttons below to pass or add cards.")

        if st.session_state.session_id:
            st.caption(f"Anonymous session: `{st.session_state.session_id[:8]}…` · left pass hides an item for this session.")
            if st.button("Load / refresh feed"):
                result = api("POST", "/feed", json={
                    "session_id": st.session_state.session_id,
                    "category": category,
                    "limit": 12,
                    "max_price": maximum if maximum > 0 else None,
                    "preferred_size": size.strip() or None,
                    "preferred_brands": [b.strip() for b in brands.split(",") if b.strip()],
                })
                if result:
                    st.session_state.feed = result
                    st.session_state.card_index = 0
            feed = st.session_state.feed
            cards = feed.get("cards", []) if feed else []
            index = st.session_state.card_index
            if feed and index < len(cards):
                card = cards[index]
                if card["impression_id"] not in st.session_state.rendered_ids:
                    rendered = api("POST", f"/impressions/{card['impression_id']}/rendered")
                    if rendered:
                        st.session_state.rendered_ids.add(card["impression_id"])
                image_column, detail_column = st.columns([1, 1])
                with image_column:
                    if card["image_urls"]:
                        st.image(card["image_urls"][0], use_container_width=True)
                with detail_column:
                    st.caption(f"Source: {card['source']}")
                    st.markdown(f"### {card['title']}")
                    st.markdown(f"**{card['price_amount']} {card['currency']}**")
                    if card["buyer_total_amount"]:
                        st.caption(f"Marketplace buyer total shown: {card['buyer_total_amount']} {card['currency']}.")
                    st.write(" · ".join(filter(None, [card["brand"], card["attributes"].get("size"), card["attributes"].get("condition")])))
                    st.warning("Availability is unconfirmed. Verify the listing and final terms on its marketplace.")
                    st.metric("Purchase probability estimate", f"{card['purchase_probability_estimate']:.1%}")
                    st.caption("Cold-start estimate from reported purchases, with session preferences used for ordering. It is not a guaranteed outcome.")
                    st.link_button("Open listing details", card["offer_url"])
                st.caption(f"Card {index + 1} of {len(cards)} · model `{feed['model_version']}`")

                def action(event_type: str):
                    event_id = str(uuid4())
                    result = api("POST", "/events", json={
                        "event_id": event_id,
                        "session_id": st.session_state.session_id,
                        "anonymous_id": st.session_state.anonymous_id,
                        "event_type": event_type,
                        "impression_id": card["impression_id"],
                        "offer_id": card["id"],
                    })
                    if result:
                        st.session_state.last_event_id = event_id
                        st.session_state.card_index += 1
                        st.rerun()

                pass_column, add_column = st.columns(2)
                with pass_column:
                    if st.button("Pass", use_container_width=True):
                        action("swipe_left")
                with add_column:
                    if st.button("Add to cart", type="primary", use_container_width=True):
                        action("swipe_right")
                if st.session_state.last_event_id and st.button("Undo last action"):
                    undone = api("POST", "/events", json={
                        "event_id": str(uuid4()), "session_id": st.session_state.session_id,
                        "anonymous_id": st.session_state.anonymous_id, "event_type": "undo",
                        "undo_of": st.session_state.last_event_id,
                    })
                    if undone:
                        st.session_state.last_event_id = None
                        st.session_state.card_index = max(st.session_state.card_index - 1, 0)
                        st.rerun()
            elif feed:
                st.success("No more eligible cards in this batch. Load another feed or change the category/filter.")

with cart_tab:
    st.subheader("Cart and marketplace handoff")
    if not health:
        st.info("Start the backend to view the cart.")
    else:
        cart = api("GET", f"/cart/{st.session_state.anonymous_id}") or {"items": [], "item_count": 0, "seller_price_totals": {}}
        seller_prices = ", ".join(f"{amount} {currency}" for currency, amount in cart.get("seller_price_totals", {}).items()) or "0.00"
        st.metric("Items", cart["item_count"], f"Seller prices: {seller_prices}")
        for item in cart["items"]:
            row = st.columns([4, 1, 1])
            row[0].write(f"**{item['title']}** · {item['price_snapshot']} {item['currency']} · {item['brand'] or 'No brand'}")
            row[1].link_button("Open listing", item["offer_url"])
            if row[2].button("Remove", key=f"remove-{item['id']}") and st.session_state.session_id:
                api("DELETE", f"/cart/{st.session_state.anonymous_id}/{item['id']}", params={"session_id": st.session_state.session_id})
                st.rerun()
        if cart["items"]:
            if not st.session_state.session_id:
                st.info("Start a shopping session before checkout handoff.")
            elif st.button("Continue to marketplace listings", type="primary"):
                handoff = api("POST", f"/checkout/{st.session_state.anonymous_id}", json={"session_id": st.session_state.session_id})
                if handoff:
                    st.warning(handoff["message"])
                    for listing in handoff["listings"]:
                        st.link_button("Continue to this listing", listing["url"])

with metrics_tab:
    st.subheader("Data and event health")
    if health:
        summary = api("GET", "/metrics/summary")
        if summary:
            left, middle, right = st.columns(3)
            left.metric("Active offers", summary["active_offers"])
            middle.metric("Rendered impressions", summary["rendered_impressions"])
            right.metric("Reported purchases", summary["purchases_reported"])
            st.write("Model version:", summary["model_version"])
            st.dataframe(summary["category_coverage"], hide_index=True, use_container_width=True)

st.caption("Marketplace listings are unique seller offers. This demo stores a wishlist/cart and links out for purchase; it cannot reserve stock, collect payment, or confirm an order.")
