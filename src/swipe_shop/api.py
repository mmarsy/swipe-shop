from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

import uvicorn
from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .db import (
    CartLine,
    CheckoutHandoff,
    FeedSlate,
    Impression,
    InteractionEvent,
    OfferRow,
    OfferSnapshot,
    SessionLocal,
    ShoppingSession,
    UserPreferenceState,
    get_db,
    initialize_database,
)
from .service import MODEL_VERSION, add_cart, handoff, import_offers, new_session, recommend, update_profile_state


@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize_database()
    yield


app = FastAPI(title="SwipeShop API", version="0.1.0", lifespan=lifespan)
CLIENT_PAGE = Path(__file__).parent / "static" / "swipe_client.html"


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def swipe_client():
    return CLIENT_PAGE.read_text(encoding="utf-8")


def utc_iso(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


class ImportRequest(BaseModel):
    query: str = ""
    search_url: str | None = None
    limit: int = Field(default=30, ge=1, le=100)
    source: Literal["all", "vinted", "ebay"] = "all"


class SessionRequest(BaseModel):
    anonymous_id: str = Field(min_length=8, max_length=100)
    category: str | None = None


class FeedRequest(BaseModel):
    session_id: str
    category: str
    limit: int = Field(default=12, ge=1, le=30)
    max_price: Decimal | None = Field(default=None, gt=0)
    preferred_size: str | None = None
    preferred_brands: list[str] = Field(default_factory=list)


ActionType = Literal[
    "swipe_left", "swipe_right", "add_to_cart", "remove_from_cart", "undo",
    "checkout_start", "purchase", "cancelled", "returned", "session_end",
]


class ActionRequest(BaseModel):
    event_id: str = Field(min_length=8, max_length=100)
    session_id: str
    anonymous_id: str
    event_type: ActionType
    impression_id: str | None = None
    offer_id: str | None = None
    undo_of: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class CheckoutRequest(BaseModel):
    session_id: str


def offer_payload(item: OfferRow) -> dict[str, Any]:
    return {
        "id": item.id,
        "source": item.source,
        "title": item.title,
        "description": item.description,
        "brand": item.brand,
        "category": item.category,
        "attributes": item.attributes or {},
        "price_amount": str(item.price_amount),
        "buyer_total_amount": str(item.buyer_total_amount) if item.buyer_total_amount is not None else None,
        "currency": item.currency,
        "image_urls": item.image_urls or [],
        "offer_url": item.offer_url,
        "availability": item.availability,
        "observed_at": utc_iso(item.observed_at),
    }


@app.get("/health")
def health(db: Session = Depends(get_db)):
    db.execute(select(1))
    return {"status": "ok", "database": "ok"}


@app.post("/catalog/import")
def catalog_import(request: ImportRequest, db: Session = Depends(get_db)):
    try:
        count = import_offers(db, request.query, request.search_url, request.limit, request.source)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"imported": count, "categories": _categories(db)}


def _categories(db: Session) -> list[dict[str, Any]]:
    rows = db.query(OfferRow.category, func.count(OfferRow.id)).filter(
        OfferRow.active.is_(True)
    ).group_by(OfferRow.category).order_by(OfferRow.category).all()
    return [{"name": row[0], "offer_count": row[1]} for row in rows]


@app.get("/catalog/categories")
def catalog_categories(db: Session = Depends(get_db)):
    return _categories(db)


@app.get("/catalog/offers")
def catalog_offers(category: str | None = None, limit: int = 50, db: Session = Depends(get_db)):
    if not 1 <= limit <= 100:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 100")
    stmt = select(OfferRow).where(OfferRow.active.is_(True)).order_by(OfferRow.observed_at.desc()).limit(limit)
    if category:
        stmt = stmt.where(OfferRow.category == category)
    return [offer_payload(item) for item in db.scalars(stmt).all()]


@app.get("/catalog/offers/{offer_id}/price-history")
def offer_price_history(offer_id: str, db: Session = Depends(get_db)):
    if db.get(OfferRow, offer_id) is None:
        raise HTTPException(status_code=404, detail="Offer not found")
    snapshots = db.query(OfferSnapshot).filter_by(offer_id=offer_id).order_by(OfferSnapshot.observed_at).all()
    return [
        {"observed_at": utc_iso(row.observed_at), "price_amount": str(row.price_amount),
         "buyer_total_amount": str(row.buyer_total_amount) if row.buyer_total_amount is not None else None,
         "currency": row.currency, "availability": row.availability}
        for row in snapshots
    ]


@app.post("/sessions", status_code=201)
def create_session(request: SessionRequest, db: Session = Depends(get_db)):
    session = new_session(db, request.anonymous_id, request.category)
    return {"id": session.id, "anonymous_id": session.anonymous_id, "category": session.category}


@app.get("/profile/{anonymous_id}")
def get_profile(anonymous_id: str, db: Session = Depends(get_db)):
    profile = db.get(UserPreferenceState, anonymous_id)
    if profile is None:
        return {
            "anonymous_id": anonymous_id,
            "model_version": "profile-v1",
            "updated_at": None,
            "category_affinities": {},
            "top_preferences": [],
            "price_bands": {},
        }
    ranked_features = sorted(
        profile.feature_weights.items(), key=lambda row: abs(float(row[1])), reverse=True
    )[:30]
    price_bands = {}
    for category, stats in (profile.price_stats or {}).items():
        weight = float(stats.get("weight", 0.0))
        if weight > 0:
            price_bands[category] = round(float(stats["weighted_sum"]) / weight, 2)
    return {
        "anonymous_id": anonymous_id,
        "model_version": profile.model_version,
        "updated_at": utc_iso(profile.updated_at),
        "category_affinities": profile.category_weights or {},
        "top_preferences": [{"feature": key, "weight": round(float(value), 3)} for key, value in ranked_features],
        "price_bands": price_bands,
    }


@app.post("/feed")
def get_feed(request: FeedRequest, db: Session = Depends(get_db)):
    session = db.get(ShoppingSession, request.session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Shopping session not found")
    category_exists = db.query(OfferRow.id).filter_by(category=request.category, active=True).first()
    if category_exists is None:
        raise HTTPException(status_code=404, detail="No imported offers for this category")
    session.category = request.category
    db.commit()
    slate, recommendations = recommend(
        db, session, request.category, request.limit, request.max_price,
        request.preferred_size, request.preferred_brands,
    )
    impressions = {
        row.offer_id: row
        for row in db.query(Impression).filter_by(slate_id=slate.id).all()
    }
    return {
        "slate_id": slate.id,
        "model_version": slate.model_version,
        "category": request.category,
        "cards": [
            {
                **offer_payload(item),
                "impression_id": impressions[item.id].id,
                "position": impressions[item.id].position,
                "purchase_probability_estimate": round(probability, 4),
            }
            for item, probability in recommendations
        ],
    }


@app.post("/impressions/{impression_id}/rendered")
def mark_rendered(impression_id: str, db: Session = Depends(get_db)):
    row = db.get(Impression, impression_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Impression not found")
    if not row.rendered:
        row.rendered = True
        row.rendered_at = datetime.now(timezone.utc).replace(tzinfo=None)
        db.commit()
    return {"impression_id": row.id, "rendered": row.rendered}


@app.post("/events", status_code=201)
def create_event(request: ActionRequest, db: Session = Depends(get_db)):
    existing = db.get(InteractionEvent, request.event_id)
    if existing:
        return {"event_id": existing.event_id, "duplicate": True, "event_type": existing.event_type}
    session = db.get(ShoppingSession, request.session_id)
    if session is None or session.anonymous_id != request.anonymous_id:
        raise HTTPException(status_code=404, detail="Shopping session not found for this anonymous user")
    impression = None
    if request.impression_id:
        impression = db.get(Impression, request.impression_id)
        if impression is None or impression.session_id != session.id or not impression.rendered:
            raise HTTPException(status_code=409, detail="Action must reference a rendered impression in this session")
    if request.event_type in {"swipe_left", "swipe_right", "add_to_cart", "purchase", "returned", "cancelled"}:
        if impression is None:
            raise HTTPException(status_code=422, detail="This action requires an impression_id")
        if request.offer_id and request.offer_id != impression.offer_id:
            raise HTTPException(status_code=409, detail="Offer does not match the impression")
        offer_id = impression.offer_id
    else:
        offer_id = request.offer_id or (impression.offer_id if impression else None)

    if request.event_type == "purchase":
        handoff_exists = db.query(CheckoutHandoff.id).filter_by(
            anonymous_id=session.anonymous_id, offer_id=offer_id
        ).first()
        if not handoff_exists:
            raise HTTPException(status_code=409, detail="A purchase report requires a prior marketplace handoff for this listing")
    if request.event_type == "undo" and not request.undo_of:
        raise HTTPException(status_code=422, detail="Undo requires the event_id of the action to reverse")

    event = InteractionEvent(
        event_id=request.event_id,
        session_id=session.id,
        anonymous_id=session.anonymous_id,
        impression_id=impression.id if impression else None,
        offer_id=offer_id,
        event_type=request.event_type,
        payload={**request.payload, "undo_of": request.undo_of},
    )
    db.add(event)
    if request.event_type in {"swipe_right", "add_to_cart"} and offer_id:
        item = db.get(OfferRow, offer_id)
        if item is None or not item.active:
            raise HTTPException(status_code=409, detail="Offer is no longer active")
        add_cart(db, session.anonymous_id, item)
    elif request.event_type == "remove_from_cart" and offer_id:
        db.query(CartLine).filter_by(anonymous_id=session.anonymous_id, offer_id=offer_id).delete()
    elif request.event_type == "undo" and request.undo_of:
        previous = db.get(InteractionEvent, request.undo_of)
        if previous is None or previous.session_id != session.id or previous.event_type == "undo":
            raise HTTPException(status_code=409, detail="Undo target not found in this session")
        already_undone = db.query(InteractionEvent.event_id).filter(
            InteractionEvent.event_type == "undo",
            InteractionEvent.payload["undo_of"].as_string() == previous.event_id,
        ).first()
        if already_undone:
            raise HTTPException(status_code=409, detail="Action has already been undone")
        event.offer_id = previous.offer_id
        event.payload["undo_of_offer"] = previous.offer_id
        if previous.event_type in {"swipe_right", "add_to_cart"} and previous.offer_id:
            db.query(CartLine).filter_by(anonymous_id=session.anonymous_id, offer_id=previous.offer_id).delete()
    update_profile_state(db, session, event)
    db.commit()
    return {"event_id": event.event_id, "duplicate": False, "event_type": event.event_type}


@app.get("/cart/{anonymous_id}")
def get_cart(anonymous_id: str, db: Session = Depends(get_db)):
    lines = db.query(CartLine).filter_by(anonymous_id=anonymous_id).all()
    payload = []
    totals: dict[str, Decimal] = {}
    for line in lines:
        item = db.get(OfferRow, line.offer_id)
        if item is None:
            continue
        totals[line.currency] = totals.get(line.currency, Decimal("0.00")) + line.price_snapshot
        payload.append({**offer_payload(item), "price_snapshot": str(line.price_snapshot), "added_at": utc_iso(line.added_at)})
    single_currency = next(iter(totals)) if len(totals) == 1 else None
    return {
        "items": payload,
        "item_count": len(payload),
        "seller_price_total": str(totals[single_currency]) if single_currency else None,
        "currency": single_currency,
        "seller_price_totals": {currency: str(amount) for currency, amount in totals.items()},
    }


@app.delete("/cart/{anonymous_id}/{offer_id}")
def remove_cart_line(anonymous_id: str, offer_id: str, session_id: str, db: Session = Depends(get_db)):
    session = db.get(ShoppingSession, session_id)
    if session is None or session.anonymous_id != anonymous_id:
        raise HTTPException(status_code=404, detail="Shopping session not found")
    count = db.query(CartLine).filter_by(anonymous_id=anonymous_id, offer_id=offer_id).delete()
    if count:
        event = InteractionEvent(
            event_id=str(uuid4()), session_id=session.id, anonymous_id=anonymous_id,
            offer_id=offer_id, event_type="remove_from_cart", payload={},
        )
        db.add(event)
        update_profile_state(db, session, event)
    db.commit()
    if not count:
        raise HTTPException(status_code=404, detail="Cart item not found")
    return {"removed": offer_id}


@app.post("/checkout/{anonymous_id}")
def checkout_handoff(anonymous_id: str, request: CheckoutRequest, db: Session = Depends(get_db)):
    session = db.get(ShoppingSession, request.session_id)
    if session is None or session.anonymous_id != anonymous_id:
        raise HTTPException(status_code=404, detail="Shopping session not found")
    records, stale = handoff(db, anonymous_id)
    if not records:
        detail = "The cart has no recent active marketplace listings"
        if stale:
            detail += "; refresh the catalogue before trying again"
        raise HTTPException(status_code=409, detail=detail)
    for row in records:
        event = InteractionEvent(
            event_id=str(uuid4()), session_id=session.id, anonymous_id=anonymous_id,
            offer_id=row.offer_id, event_type="checkout_start", payload={"handoff_id": row.id},
        )
        db.add(event)
        update_profile_state(db, session, event)
    db.commit()
    return {
        "mode": "external_marketplace_handoff",
        "message": "Review the current price, availability, shipping, and final total on the marketplace. No order or payment was placed in this app.",
        "skipped_stale_offer_ids": stale,
        "listings": [{"offer_id": row.offer_id, "url": row.offer_url} for row in records],
    }


@app.get("/metrics/summary")
def metrics_summary(db: Session = Depends(get_db)):
    return {
        "active_offers": db.query(OfferRow).filter(OfferRow.active.is_(True)).count(),
        "rendered_impressions": db.query(Impression).filter(Impression.rendered.is_(True)).count(),
        "events": db.query(InteractionEvent).count(),
        "purchases_reported": db.query(InteractionEvent).filter_by(event_type="purchase").count(),
        "external_handoffs": db.query(CheckoutHandoff).count(),
        "category_coverage": _categories(db),
        "model_version": MODEL_VERSION,
    }


def main() -> None:
    initialize_database()
    uvicorn.run("swipe_shop.api:app", host="127.0.0.1", port=8000, reload=False)


if __name__ == "__main__":
    main()
