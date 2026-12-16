from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from math import exp
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import (
    CartLine,
    CheckoutHandoff,
    FeedSlate,
    Impression,
    InteractionEvent,
    OfferRow,
    OfferSnapshot,
    ShoppingSession,
)
from .models import Offer
from .errors import ScrapeError
from .marketplaces import EbayScraper

MODEL_VERSION = "content-session-v1"
FRESHNESS_HOURS = 24


def import_offers(db: Session, query: str = "", search_url: str | None = None, limit: int = 30) -> int:
    offers: list[Offer] = []
    for page in EbayScraper().iter_pages(query, search_url=search_url, limit=limit):
        offers.extend(page)
    if not offers:
        raise ScrapeError("No marketplace offers were returned")
    return store_offers(db, offers, query)


def store_offers(db: Session, offers: list[Offer], query: str = "") -> int:
    for offer in offers:
        category = offer.category or (query.strip() or "Other")
        row = db.get(OfferRow, offer.id)
        if row is None:
            row = OfferRow(id=offer.id)
            db.add(row)
        row.source = offer.source
        row.title = offer.title
        row.description = offer.description
        row.brand = offer.brand
        row.category = category
        row.attributes = offer.attributes
        row.image_urls = [str(url) for url in offer.image_urls]
        row.price_amount = offer.price_amount
        row.currency = offer.currency
        row.buyer_total_amount = offer.buyer_total_amount
        row.offer_url = str(offer.offer_url)
        row.availability = "unknown"
        row.active = True
        row.observed_at = offer.observed_at.replace(tzinfo=None)
        db.flush()
        db.add(
            OfferSnapshot(
                offer_id=offer.id,
                observed_at=offer.observed_at.replace(tzinfo=None),
                price_amount=offer.price_amount,
                buyer_total_amount=offer.buyer_total_amount,
                currency=offer.currency,
                availability="unknown",
            )
        )
    db.commit()
    return len(offers)


def new_session(db: Session, anonymous_id: str, category: str | None = None) -> ShoppingSession:
    session = ShoppingSession(id=str(uuid4()), anonymous_id=anonymous_id, category=category)
    db.add(session)
    db.commit()
    return session


def _positive_weight(event_type: str) -> float:
    return {
        "purchase": 5.0,
        "swipe_right": 2.0,
        "add_to_cart": 2.0,
        "checkout_start": 0.3,
        "cancelled": -3.0,
        "returned": -3.0,
    }.get(event_type, 0.0)


def recommend(
    db: Session,
    session: ShoppingSession,
    category: str,
    limit: int = 12,
    max_price: Decimal | None = None,
    preferred_size: str | None = None,
    preferred_brands: list[str] | None = None,
) -> tuple[FeedSlate, list[tuple[OfferRow, float]]]:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    query = select(OfferRow).where(
        OfferRow.active.is_(True),
        OfferRow.category == category,
        OfferRow.currency == "PLN",
        OfferRow.availability == "unknown",  # Unknown stock is displayed as a caveat, never asserted sellable.
        OfferRow.observed_at >= now - timedelta(hours=FRESHNESS_HOURS),
    )
    if max_price is not None:
        query = query.where(OfferRow.price_amount <= max_price)
    if preferred_size:
        query = query.where(OfferRow.attributes["size"].as_string().ilike(preferred_size))
    candidates = list(db.scalars(query).all())

    past_events = list(
        db.scalars(
            select(InteractionEvent)
            .join(ShoppingSession, InteractionEvent.session_id == ShoppingSession.id)
            .where(ShoppingSession.anonymous_id == session.anonymous_id)
            .order_by(InteractionEvent.created_at.desc())
            .limit(250)
        ).all()
    )
    current_events = [event for event in past_events if event.session_id == session.id]
    undone_event_ids = {e.payload.get("undo_of") for e in past_events if e.event_type == "undo"}
    hidden = {
        e.offer_id for e in current_events
        if e.event_type == "swipe_left" and e.offer_id and e.event_id not in undone_event_ids
    }
    in_cart = set(db.scalars(select(CartLine.offer_id).where(CartLine.anonymous_id == session.anonymous_id)).all())
    candidates = [item for item in candidates if item.id not in hidden and item.id not in in_cart]

    preferences: dict[str, float] = {}
    price_samples: list[float] = []
    for event in past_events:
        if event.event_id in undone_event_ids:
            continue
        if not event.offer_id or event.event_type not in {
            "purchase", "swipe_right", "add_to_cart", "swipe_left", "cancelled", "returned"
        }:
            continue
        item = db.get(OfferRow, event.offer_id)
        if item is None:
            continue
        weight = _positive_weight(event.event_type) if event.event_type != "swipe_left" else -1.0
        if item.brand:
            preferences[f"brand:{item.brand.casefold()}"] = preferences.get(f"brand:{item.brand.casefold()}", 0) + weight
        for key, value in (item.attributes or {}).items():
            preferences[f"{key}:{value.casefold()}"] = preferences.get(f"{key}:{value.casefold()}", 0) + weight
        if weight > 0:
            price_samples.append(float(item.price_amount))

    # Cross-user category response is a weak, smoothed warm-start; purchases alone
    # determine the headline probability. Swipe/cart are rank diagnostics/signals.
    impression_count = db.query(Impression).join(FeedSlate, Impression.slate_id == FeedSlate.id).filter(FeedSlate.category == category, Impression.rendered.is_(True)).count()
    purchase_count = db.query(InteractionEvent).join(OfferRow, InteractionEvent.offer_id == OfferRow.id).filter(
        OfferRow.category == category, InteractionEvent.event_type == "purchase"
    ).count()
    reversed_purchases = db.query(InteractionEvent).join(OfferRow, InteractionEvent.offer_id == OfferRow.id).filter(
        OfferRow.category == category, InteractionEvent.event_type.in_(["cancelled", "returned"])
    ).count()
    purchase_count = max(purchase_count - reversed_purchases, 0)
    base_probability = (purchase_count + 0.5) / (impression_count + 20.0)

    preferred_brands = [b.casefold() for b in (preferred_brands or [])]
    scored_with_rank: list[tuple[OfferRow, float, float]] = []
    mean_price = sum(price_samples) / len(price_samples) if price_samples else None
    for item in candidates:
        content = 0.0
        if item.brand:
            content += preferences.get(f"brand:{item.brand.casefold()}", 0.0)
        for key, value in (item.attributes or {}).items():
            content += preferences.get(f"{key}:{value.casefold()}", 0.0)
        rank_score = content * 0.15
        if mean_price:
            relative = abs(float(item.price_amount) - mean_price) / max(mean_price, 1)
            rank_score -= min(relative, 2.0) * 0.2
        if preferred_brands and item.brand and item.brand.casefold() in preferred_brands:
            rank_score += 2.0
        # A tiny bounded freshness preference helps newly scraped inventory surface.
        age_hours = max((now - item.observed_at).total_seconds() / 3600, 0)
        rank_score += max(0.0, 0.2 * (1 - age_hours / FRESHNESS_HOURS))
        # Session affinity adjusts a smoothed purchase prior conservatively.
        probability = min(0.95, max(0.001, base_probability * exp(max(-1.0, min(1.0, rank_score * 0.08)))))
        scored_with_rank.append((item, probability, rank_score))

    scored_with_rank.sort(key=lambda result: (result[2], result[1]), reverse=True)
    # Sequential brand diversity penalty (at most one same-brand adjacent card).
    chosen: list[tuple[OfferRow, float]] = []
    remaining = list(scored_with_rank)
    while remaining and len(chosen) < limit:
        previous_brand = chosen[-1][0].brand.casefold() if chosen and chosen[-1][0].brand else None
        index = next((i for i, (item, _, _) in enumerate(remaining) if not previous_brand or not item.brand or item.brand.casefold() != previous_brand), 0)
        item, probability, _ = remaining.pop(index)
        chosen.append((item, probability))

    slate = FeedSlate(id=str(uuid4()), session_id=session.id, category=category, model_version=MODEL_VERSION)
    db.add(slate)
    db.flush()
    total = max(len(chosen), 1)
    for position, (item, _) in enumerate(chosen, start=1):
        db.add(
            Impression(
                id=str(uuid4()),
                slate_id=slate.id,
                session_id=session.id,
                offer_id=item.id,
                position=position,
                rendered=False,
                displayed_price=item.price_amount,
                currency=item.currency,
                # The initial ranker is deterministic. Its selection propensity
                # is therefore 1.0; do not pretend uniform exploration occurred.
                propensity=1.0,
            )
        )
    db.commit()
    db.refresh(slate)
    return slate, chosen


def add_cart(db: Session, anonymous_id: str, offer: OfferRow) -> CartLine:
    line = db.query(CartLine).filter_by(anonymous_id=anonymous_id, offer_id=offer.id).one_or_none()
    if line is None:
        line = CartLine(anonymous_id=anonymous_id, offer_id=offer.id, price_snapshot=offer.price_amount, currency=offer.currency)
        db.add(line)
    db.commit()
    db.refresh(line)
    return line


def handoff(db: Session, anonymous_id: str) -> tuple[list[CheckoutHandoff], list[str]]:
    lines = db.query(CartLine).filter_by(anonymous_id=anonymous_id).all()
    results = []
    stale = []
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    for line in lines:
        item = db.get(OfferRow, line.offer_id)
        if item is None or not item.active:
            continue
        if item.observed_at < now - timedelta(hours=FRESHNESS_HOURS):
            stale.append(line.offer_id)
            continue
        row = CheckoutHandoff(id=str(uuid4()), anonymous_id=anonymous_id, offer_id=item.id, offer_url=item.offer_url)
        db.add(row)
        results.append(row)
    db.commit()
    return results, stale
