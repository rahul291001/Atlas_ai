"""Income opportunities: freelance projects found, service/business ideas, evaluations."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Float, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from atlas.db import Base, utcnow


class Opportunity(Base):
    __tablename__ = "opportunities"
    __table_args__ = (UniqueConstraint("source", "external_id", name="uq_opp_source_ext"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))  # freelance | contract | idea
    source: Mapped[str] = mapped_column(String(20))  # freelancer | hn | remotive | atlas | manual
    external_id: Mapped[str] = mapped_column(String(200))
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="")
    url: Mapped[str] = mapped_column(String(1000), default="")
    budget_min: Mapped[float | None] = mapped_column(Float)  # in original currency
    budget_max: Mapped[float | None] = mapped_column(Float)
    currency: Mapped[str] = mapped_column(String(3), default="AUD")
    budget_aud_min: Mapped[float | None] = mapped_column(Float)
    budget_aud_max: Mapped[float | None] = mapped_column(Float)
    budget_type: Mapped[str] = mapped_column(String(10), default="fixed")  # fixed | hourly | unknown
    skills: Mapped[list[str]] = mapped_column(JSON, default=list)
    bids: Mapped[int | None] = mapped_column(Integer)
    avg_bid: Mapped[float | None] = mapped_column(Float)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime)
    score: Mapped[float | None] = mapped_column(Float, index=True)
    evaluation: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    plan: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    # new | shortlisted | pursuing | dismissed | won | lost
    status: Mapped[str] = mapped_column(String(12), default="new", index=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
