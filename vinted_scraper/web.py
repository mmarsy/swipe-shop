from __future__ import annotations

import streamlit as st

from .scraper import ScrapeError, VintedScraper


st.set_page_config(page_title="Vinted catalogue check", page_icon="🧥", layout="wide")
st.title("Vinted catalogue check")
st.caption("Fetch one public Vinted Poland catalogue page and inspect the normalized offer cards.")

with st.form("scrape"):
    query = st.text_input("Search terms", placeholder="e.g. kurtka adidas")
    url = st.text_input("Or catalogue URL", placeholder="https://www.vinted.pl/catalog/1908-striukes")
    limit = st.slider("Maximum offers", min_value=1, max_value=100, value=20)
    submitted = st.form_submit_button("Fetch offers")

if submitted:
    try:
        offers = VintedScraper().scrape(query, category_url=url or None, limit=limit)
        st.success(f"Parsed {len(offers)} offers")
        columns = st.columns(3)
        for index, offer in enumerate(offers):
            with columns[index % len(columns)]:
                st.image(str(offer.image_urls[0]), use_container_width=True)
                st.subheader(offer.title)
                st.write(f"**{offer.price_amount:.2f} {offer.currency}**")
                if offer.buyer_total_amount:
                    st.caption(f"Buyer total shown on Vinted: {offer.buyer_total_amount:.2f} {offer.currency}")
                st.write(" · ".join(filter(None, [offer.brand, offer.attributes.get("size"), offer.attributes.get("condition")])))
                st.link_button("Open listing on Vinted", str(offer.offer_url))
                with st.expander("Normalized data"):
                    st.json(offer.model_dump(mode="json"))
        st.download_button(
            "Download normalized JSON",
            data="\n".join(offer.model_dump_json(indent=2) for offer in offers),
            file_name="vinted-offers.json",
            mime="application/json",
        )
    except (ValueError, ScrapeError) as exc:
        st.error(str(exc))

st.info("Public catalogue data is a snapshot. Listing availability and final checkout price must be rechecked on Vinted.")
