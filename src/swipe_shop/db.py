from __future__ import annotations

import os
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, JSON, Numeric, String, UniqueConstraint, create_engine, func, inspect, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from dotenv import load_dotenv


load_dotenv()


class Base(DeclarativeBase):
    pass


class OfferRow(Base):
    __tablename__ = "offers"

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    source: Mapped[str] = mapped_column(String(32), default="unknown")
    title: Mapped[str] = mapped_column(String(500))
    description: Mapped[str | None] = mapped_column(String, nullable=True)
    brand: Mapped[str | None] = mapped_column(String(200), nullable=True)
    category: Mapped[str] = mapped_column(String(200), index=True)
    attributes: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    image_urls: Mapped[list[str]] = mapped_column(JSON, default=list)
    price_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(3))
    buyer_total_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    offer_url: Mapped[str] = mapped_column(String(2000), unique=True)
    availability: Mapped[str] = mapped_column(String(30), default="unknown")
    active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class OfferSnapshot(Base):
    __tablename__ = "offer_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    offer_id: Mapped[str] = mapped_column(ForeignKey("offers.id"), index=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    price_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    buyer_total_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    currency: Mapped[str] = mapped_column(String(3))
    availability: Mapped[str] = mapped_column(String(30))


class ShoppingSession(Base):
    __tablename__ = "shopping_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    anonymous_id: Mapped[str] = mapped_column(String(100), index=True)
    category: Mapped[str | None] = mapped_column(String(200), nullable=True)
    profile_state: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class UserPreferenceState(Base):
    __tablename__ = "user_preference_state"

    anonymous_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    feature_weights: Mapped[dict[str, float]] = mapped_column(JSON, default=dict)
    category_weights: Mapped[dict[str, float]] = mapped_column(JSON, default=dict)
    price_stats: Mapped[dict[str, dict[str, float]]] = mapped_column(JSON, default=dict)
    model_version: Mapped[str] = mapped_column(String(40), default="profile-v1")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class FeedSlate(Base):
    __tablename__ = "feed_slates"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("shopping_sessions.id"), index=True)
    category: Mapped[str] = mapped_column(String(200), index=True)
    model_version: Mapped[str] = mapped_column(String(80), default="profile-session-v2")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Impression(Base):
    __tablename__ = "impressions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    slate_id: Mapped[str] = mapped_column(ForeignKey("feed_slates.id"), index=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("shopping_sessions.id"), index=True)
    offer_id: Mapped[str] = mapped_column(ForeignKey("offers.id"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    rendered: Mapped[bool] = mapped_column(Boolean, default=False)
    displayed_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(3))
    propensity: Mapped[float | None] = mapped_column(nullable=True)
    rendered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class InteractionEvent(Base):
    __tablename__ = "interaction_events"

    event_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("shopping_sessions.id"), index=True)
    anonymous_id: Mapped[str] = mapped_column(String(100), index=True)
    impression_id: Mapped[str | None] = mapped_column(ForeignKey("impressions.id"), nullable=True, index=True)
    offer_id: Mapped[str | None] = mapped_column(ForeignKey("offers.id"), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(40), index=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


class CartLine(Base):
    __tablename__ = "cart_lines"
    __table_args__ = (UniqueConstraint("anonymous_id", "offer_id", name="uq_cart_actor_offer"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    anonymous_id: Mapped[str] = mapped_column(String(100), index=True)
    offer_id: Mapped[str] = mapped_column(ForeignKey("offers.id"), index=True)
    price_snapshot: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(3))
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CheckoutHandoff(Base):
    __tablename__ = "checkout_handoffs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    anonymous_id: Mapped[str] = mapped_column(String(100), index=True)
    offer_id: Mapped[str] = mapped_column(ForeignKey("offers.id"), index=True)
    offer_url: Mapped[str] = mapped_column(String(2000))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./swipe_shop.sqlite3")
_engine_args = {"connect_args": {"check_same_thread": False}} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, pool_pre_ping=True, **_engine_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def initialize_database() -> None:
    Base.metadata.create_all(engine)
    # create_all does not add columns to an existing SQLite/PostgreSQL table.
    with engine.begin() as connection:
        columns = {column["name"] for column in inspect(connection).get_columns("offers")}
        if "source" not in columns:
            connection.execute(text("ALTER TABLE offers ADD COLUMN source VARCHAR(32) NOT NULL DEFAULT 'unknown'"))
        session_columns = {column["name"] for column in inspect(connection).get_columns("shopping_sessions")}
        if "profile_state" not in session_columns:
            connection.execute(text("ALTER TABLE shopping_sessions ADD COLUMN profile_state JSON NOT NULL DEFAULT '{}'"))


def get_db():
    db: Session = SessionLocal()
    try:
        yield db
    finally:
        db.close()
