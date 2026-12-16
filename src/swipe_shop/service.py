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
    UserPreferenceState,
)
from .models import Offer
from .errors import MarketplaceNotConfigured, ScrapeError
from .providers import offer_sources

MODEL_VERSION = "profile-session-v2"
PROFILE_MODEL_VERSION = "profile-v1"
FRESHNESS_HOURS = 24
SESSION_HALF_LIFE_HOURS = 6.0
MAX_SESSION_ACTIONS = 50
_EVENT_WEIGHTS = {
    "purchase": 5.0,
    "swipe_right": 2.0,
    "add_to_cart": 2.0,
    "checkout_start": 0.3,
    "swipe_left": -1.0,
    "cancelled": -3.0,
    "returned": -3.0,
    "remove_from_cart": -2.0,
}


def import_offers(
    db: Session,
    query: str = "",
    search_url: str | None = None,
    limit: int = 30,
    source: str = "all",
) -> int:
    imported = 0
    errors: list[str] = []
    sources = offer_sources(query, search_url, source, limit)
    for name, pages in sources:
        try:
            for page in pages:
                imported += store_offers(db, page, query)
        except MarketplaceNotConfigured as exc:
            errors.append(str(exc))
        except (ValueError, ScrapeError) as exc:
            errors.append(f"{name}: {exc}")
    if not imported:
        detail = "; ".join(errors) or "No marketplace offers were returned"
        raise ScrapeError(detail)
    return imported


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


def _item_features(item: OfferRow) -> list[str]:
    features = []
    if item.brand:
        features.append(f"brand:{item.brand.strip().casefold()}")
    for key, value in (item.attributes or {}).items():
        if value:
            features.append(f"attribute:{key.strip().casefold()}:{value.strip().casefold()}")
    return features


def _add_weight(features: dict[str, float], keys: list[str], weight: float) -> None:
    for key in keys:
        features[key] = max(-50.0, min(50.0, features.get(key, 0.0) + weight))
        if abs(features[key]) < 0.01:
            features.pop(key)


def update_profile_state(db: Session, session: ShoppingSession, event: InteractionEvent) -> None:
    """Apply one durable event to the long-term profile and bounded session summary."""
    if event.event_type != "undo" and event.event_type not in _EVENT_WEIGHTS:
        return
    db.flush()
    profile = db.get(UserPreferenceState, session.anonymous_id)
    if profile is None:
        profile = UserPreferenceState(anonymous_id=session.anonymous_id)
        db.add(profile)

    feature_weights = dict(profile.feature_weights or {})
    category_weights = dict(profile.category_weights or {})
    price_stats = {key: dict(value) for key, value in (profile.price_stats or {}).items()}
    session_state = dict(session.profile_state or {})
    actions = list(session_state.get("actions", []))
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    if event.event_type == "undo":
        target_id = (event.payload or {}).get("undo_of")
        target = db.get(InteractionEvent, target_id) if target_id else None
        if target and target.offer_id:
            item = db.get(OfferRow, target.offer_id)
            delta = -_EVENT_WEIGHTS.get(target.event_type, 0.0)
            if item and delta:
                _add_weight(feature_weights, _item_features(item), delta)
                category_weights[item.category] = max(-50.0, min(50.0, category_weights.get(item.category, 0.0) + delta))
                if target.event_type in {"purchase", "swipe_right", "add_to_cart"}:
                    stats = price_stats.get(item.category, {"weighted_sum": 0.0, "weight": 0.0})
                    stats["weighted_sum"] += delta * float(item.price_amount)
                    stats["weight"] = max(0.0, stats["weight"] + delta)
                    if stats["weight"] < 0.01:
                        price_stats.pop(item.category, None)
                    else:
                        price_stats[item.category] = stats
                elif target.event_type in {"cancelled", "returned"}:
                    price_delta = -float((target.payload or {}).get("profile_price_weight_delta", 0.0))
                    if price_delta:
                        stats = price_stats.setdefault(item.category, {"weighted_sum": 0.0, "weight": 0.0})
                        stats["weighted_sum"] += price_delta * float(item.price_amount)
                        stats["weight"] = max(0.0, stats["weight"] + price_delta)
                        if stats["weight"] < 0.01:
                            price_stats.pop(item.category, None)
            actions = [
                {**action, "weight": 0.0} if action.get("event_id") == target_id else action
                for action in actions
            ]
    else:
        weight = _EVENT_WEIGHTS.get(event.event_type, 0.0)
        item = db.get(OfferRow, event.offer_id) if event.offer_id else None
        if item and weight:
            _add_weight(feature_weights, _item_features(item), weight)
            category_weights[item.category] = max(-50.0, min(50.0, category_weights.get(item.category, 0.0) + weight))
            if event.event_type in {"purchase", "swipe_right", "add_to_cart"}:
                stats = price_stats.setdefault(item.category, {"weighted_sum": 0.0, "weight": 0.0})
                stats["weighted_sum"] += weight * float(item.price_amount)
                stats["weight"] += weight
            elif event.event_type in {"cancelled", "returned"}:
                stats = price_stats.get(item.category)
                price_delta = -min(abs(weight), float(stats.get("weight", 0.0))) if stats else 0.0
                if price_delta:
                    stats["weighted_sum"] += price_delta * float(item.price_amount)
                    stats["weight"] += price_delta
                    if stats["weight"] < 0.01:
                        price_stats.pop(item.category, None)
                    event.payload = {**(event.payload or {}), "profile_price_weight_delta": price_delta}
            actions.append({
                "event_id": event.event_id,
                "created_at": now.isoformat(),
                "weight": weight,
                "features": _item_features(item),
                "category": item.category,
                "price": float(item.price_amount),
            })

    actions = actions[-MAX_SESSION_ACTIONS:]
    session_features: dict[str, float] = {}
    session_category_weights: dict[str, float] = {}
    price_sum = 0.0
    price_weight = 0.0
    for action in actions:
        event_time = datetime.fromisoformat(action["created_at"])
        age_hours = max((now - event_time).total_seconds() / 3600.0, 0.0)
        decay = exp(-0.69314718056 * age_hours / SESSION_HALF_LIFE_HOURS)
        weight = float(action.get("weight", 0.0)) * decay
        for feature in action.get("features", []):
            session_features[feature] = max(-20.0, min(20.0, session_features.get(feature, 0.0) + weight))
        category = action.get("category")
        if category and weight:
            session_category_weights[category] = session_category_weights.get(category, 0.0) + weight
        if weight > 0 and action.get("price") is not None:
            price_sum += weight * float(action["price"])
            price_weight += weight

    profile.feature_weights = feature_weights
    profile.category_weights = category_weights
    profile.price_stats = price_stats
    profile.model_version = PROFILE_MODEL_VERSION
    profile.updated_at = now
    session.profile_state = {
        "model_version": PROFILE_MODEL_VERSION,
        "actions": actions,
        "feature_weights": session_features,
        "category_weights": session_category_weights,
        "price_mean": price_sum / price_weight if price_weight else None,
        "price_weight": price_weight,
        "updated_at": now.isoformat(),
    }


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

    current_events = list(
        db.scalars(
            select(InteractionEvent)
            .where(InteractionEvent.session_id == session.id)
            .order_by(InteractionEvent.created_at.desc())
            .limit(250)
        ).all()
    )
    undone_event_ids = {e.payload.get("undo_of") for e in current_events if e.event_type == "undo"}
    hidden = {
        e.offer_id for e in current_events
        if e.event_type == "swipe_left" and e.offer_id and e.event_id not in undone_event_ids
    }
    in_cart = set(db.scalars(select(CartLine.offer_id).where(CartLine.anonymous_id == session.anonymous_id)).all())
    candidates = [item for item in candidates if item.id not in hidden and item.id not in in_cart]

    profile = db.get(UserPreferenceState, session.anonymous_id)
    preferences = dict(profile.feature_weights or {}) if profile else {}
    session_profile = dict(session.profile_state or {})
    session_preferences = dict(session_profile.get("feature_weights", {}))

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
    category_affinity = float((profile.category_weights or {}).get(category, 0.0)) if profile else 0.0
    base_probability *= exp(max(-0.5, min(0.5, category_affinity * 0.025)))

    preferred_brands = [b.casefold() for b in (preferred_brands or [])]
    scored_with_rank: list[tuple[OfferRow, float, float]] = []
    long_term_price = (profile.price_stats or {}).get(category, {}) if profile else {}
    long_term_weight = float(long_term_price.get("weight", 0.0))
    long_term_mean = (
        float(long_term_price["weighted_sum"]) / long_term_weight
        if long_term_weight > 0 else None
    )
    session_mean = session_profile.get("price_mean")
    if long_term_mean is not None and session_mean is not None:
        session_weight = min(float(session_profile.get("price_weight", 0.0)), 6.0)
        mean_price = (long_term_mean * long_term_weight + float(session_mean) * session_weight) / (long_term_weight + session_weight)
    else:
        mean_price = long_term_mean if long_term_mean is not None else session_mean
    for item in candidates:
        content = 0.0
        for feature in _item_features(item):
            content += preferences.get(feature, 0.0) + 0.7 * session_preferences.get(feature, 0.0)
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
