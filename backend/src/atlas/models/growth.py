"""Models for ventures (business builder), goals & habits, knowledge vault, budgets and interview practice."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from atlas.db import Base, utcnow


# ------------------------------------------------------------------ Venture Studio

class Venture(Base):
    __tablename__ = "ventures"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    tagline: Mapped[str] = mapped_column(String(300), default="")
    # idea | validating | launching | operating | paused
    stage: Mapped[str] = mapped_column(String(15), default="idea", index=True)
    opportunity_id: Mapped[int | None] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(Text, default="")
    target_customers: Mapped[str] = mapped_column(Text, default="")
    offer: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)  # packages: name, price, includes
    canvas: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # lean canvas blocks
    checklist: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)  # launch steps
    names: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)  # name ideas + domain checks
    pricing: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # calculator inputs/outputs
    business: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # ABN, legal name, GST, payment details
    site_html: Mapped[str] = mapped_column(Text, default="")
    revenue_goal_monthly: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class Lead(Base):
    __tablename__ = "leads"

    id: Mapped[int] = mapped_column(primary_key=True)
    venture_id: Mapped[int] = mapped_column(ForeignKey("ventures.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    company: Mapped[str] = mapped_column(String(160), default="")
    email: Mapped[str] = mapped_column(String(320), default="")
    source: Mapped[str] = mapped_column(String(80), default="")
    # new | contacted | conversation | proposal | won | lost
    stage: Mapped[str] = mapped_column(String(15), default="new", index=True)
    value: Mapped[float | None] = mapped_column(Float)
    next_action: Mapped[str] = mapped_column(String(300), default="")
    next_date: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str] = mapped_column(Text, default="")
    history: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class Invoice(Base):
    __tablename__ = "invoices"

    id: Mapped[int] = mapped_column(primary_key=True)
    venture_id: Mapped[int] = mapped_column(ForeignKey("ventures.id", ondelete="CASCADE"), index=True)
    lead_id: Mapped[int | None] = mapped_column(Integer)
    number: Mapped[str] = mapped_column(String(30), unique=True)
    client_name: Mapped[str] = mapped_column(String(200))
    client_email: Mapped[str] = mapped_column(String(320), default="")
    client_address: Mapped[str] = mapped_column(Text, default="")
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)  # description, quantity, unit_price (ex GST)
    gst_registered: Mapped[bool] = mapped_column(Boolean, default=False)
    subtotal_cents: Mapped[int] = mapped_column(Integer, default=0)
    gst_cents: Mapped[int] = mapped_column(Integer, default=0)
    total_cents: Mapped[int] = mapped_column(Integer, default=0)
    issue_date: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10), default="draft", index=True)  # draft | sent | paid | void
    paid_date: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


# ------------------------------------------------------------------ Goals & habits

class Goal(Base):
    __tablename__ = "goals"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    area: Mapped[str] = mapped_column(String(20), default="personal")  # career | money | business | health | learning | personal
    why: Mapped[str] = mapped_column(Text, default="")
    target_value: Mapped[float | None] = mapped_column(Float)
    current_value: Mapped[float] = mapped_column(Float, default=0)
    unit: Mapped[str] = mapped_column(String(20), default="")
    deadline: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10), default="active", index=True)  # active | done | dropped
    milestones: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)  # title, done
    history: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)  # date, value, note
    link: Mapped[str] = mapped_column(String(60), default="")  # e.g. "venture:3", "budget:savings"
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class Habit(Base):
    __tablename__ = "habits"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(160))
    target_per_week: Mapped[int] = mapped_column(Integer, default=7)
    reminder_time: Mapped[str | None] = mapped_column(String(5))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class HabitCheck(Base):
    __tablename__ = "habit_checks"
    __table_args__ = (UniqueConstraint("habit_id", "day", name="uq_habit_day"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    habit_id: Mapped[int] = mapped_column(ForeignKey("habits.id", ondelete="CASCADE"), index=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    note: Mapped[str] = mapped_column(String(300), default="")


# ------------------------------------------------------------------ Knowledge vault

class VaultDoc(Base):
    __tablename__ = "vault_docs"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(10), default="note")  # note | file
    filename: Mapped[str] = mapped_column(String(255), default="")
    text: Mapped[str] = mapped_column(Text)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    embedded: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class VaultChunk(Base):
    __tablename__ = "vault_chunks"

    id: Mapped[int] = mapped_column(primary_key=True)
    doc_id: Mapped[int] = mapped_column(ForeignKey("vault_docs.id", ondelete="CASCADE"), index=True)
    idx: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float] | None] = mapped_column(JSON)


# ------------------------------------------------------------------ Finance budgets

class Budget(Base):
    __tablename__ = "fin_budgets"

    id: Mapped[int] = mapped_column(primary_key=True)
    category: Mapped[str] = mapped_column(String(40), unique=True)
    monthly_limit: Mapped[float] = mapped_column(Float)
    hard_limit: Mapped[bool] = mapped_column(Boolean, default=False)  # "check in with me" when crossed
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


# ------------------------------------------------------------------ Interview practice

class InterviewSession(Base):
    __tablename__ = "interview_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int | None] = mapped_column(Integer, index=True)
    role: Mapped[str] = mapped_column(String(300), default="")
    turns: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)  # role: interviewer|candidate, text, feedback
    status: Mapped[str] = mapped_column(String(10), default="active")  # active | finished
    feedback: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
