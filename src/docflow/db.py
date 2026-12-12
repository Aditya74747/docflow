"""Database models. Works on Postgres (production) and SQLite (dev/tests)."""
from __future__ import annotations

import datetime as dt
from contextlib import contextmanager

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, create_engine, func, inspect, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

from .config import get_settings


class Base(DeclarativeBase):
    type_annotation_map = {dict: JSON, list: JSON}


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str] = mapped_column(String(512))
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    mime: Mapped[str] = mapped_column(String(100))
    source: Mapped[str] = mapped_column(String(32), default="upload")  # upload|email|api|eval
    stored_path: Mapped[str] = mapped_column(String(1024))
    page_images: Mapped[list] = mapped_column(default=list)  # relative paths of normalised PNG pages
    page_sizes: Mapped[list] = mapped_column(default=list)  # [[w,h], ...]

    # queued -> processing -> auto_approved | needs_review -> approved | rejected ; failed
    status: Mapped[str] = mapped_column(String(32), default="queued", index=True)
    doc_type: Mapped[str | None] = mapped_column(String(32))
    doc_type_confidence: Mapped[float | None] = mapped_column(Float)

    extracted: Mapped[dict | None] = mapped_column(JSON)  # model output (never overwritten)
    final: Mapped[dict | None] = mapped_column(JSON)  # after human review (or = extracted if auto)
    field_confidence: Mapped[dict | None] = mapped_column(JSON)  # path -> 0..1
    field_boxes: Mapped[dict | None] = mapped_column(JSON)  # path -> {page, bbox:[x0,y0,x1,y1] in 0..1}
    validation: Mapped[list | None] = mapped_column(JSON)  # list of check results
    routing_reason: Mapped[str | None] = mapped_column(Text)
    ocr_text: Mapped[str | None] = mapped_column(Text)
    payment_qr: Mapped[dict | None] = mapped_column(JSON)  # decoded Swiss QR-bill / EPC GiroCode, if any
    hidden_text: Mapped[str | None] = mapped_column(Text)  # PDF text the page does not show (guard.py)
    einvoice: Mapped[dict | None] = mapped_column(JSON)  # structured e-invoice found: {"format", "source"}
    error: Mapped[str | None] = mapped_column(Text)

    model_used: Mapped[str | None] = mapped_column(String(200))
    tiers_tried: Mapped[int] = mapped_column(Integer, default=0)
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)

    audit: Mapped[bool] = mapped_column(default=False)  # sampled from auto-approved for QA
    reviewer: Mapped[str | None] = mapped_column(String(200))
    review_seconds: Mapped[float | None] = mapped_column(Float)
    exported_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    paid_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))  # set from the payment plan

    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    processed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))

    corrections: Mapped[list[Correction]] = relationship(back_populates="document", cascade="all, delete-orphan")


class Correction(Base):
    """One row per field a human changed. This is the labelled data for the learning loop."""

    __tablename__ = "corrections"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    doc_type: Mapped[str] = mapped_column(String(32))
    field_path: Mapped[str] = mapped_column(String(200), index=True)
    predicted: Mapped[str | None] = mapped_column(Text)
    corrected: Mapped[str | None] = mapped_column(Text)
    model_confidence: Mapped[float | None] = mapped_column(Float)
    model_used: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    document: Mapped[Document] = relationship(back_populates="corrections")


class PurchaseOrder(Base):
    """Stand-in for the ERP PO table used for the 'PO exists' and 2-way-match checks."""

    __tablename__ = "purchase_orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    po_number: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    vendor_name: Mapped[str] = mapped_column(String(300))
    vendor_vat_id: Mapped[str | None] = mapped_column(String(64))
    currency: Mapped[str] = mapped_column(String(3), default="EUR")
    amount_total: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(32), default="open")  # open|closed


class Vendor(Base):
    """Vendor master data (mirror of the ERP's). Used to confirm who sent the invoice and to
    catch bank-detail fraud: an invoice whose IBAN differs from the master IBAN is never auto-paid."""

    __tablename__ = "vendors"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(300), index=True)
    vat_id: Mapped[str | None] = mapped_column(String(64))
    iban: Mapped[str | None] = mapped_column(String(64))
    erp_id: Mapped[str | None] = mapped_column(String(64))
    # Blocked vendors (sanctions, known fraud, terminated contracts) are never paid; their
    # IBANs are blocked too, whatever name is printed next to them.
    blocked: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")


class SpendLedger(Base):
    """Every model call, for the budget guard and cost dashboard."""

    __tablename__ = "spend_ledger"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int | None] = mapped_column(Integer, index=True)
    stage: Mapped[str] = mapped_column(String(32))  # classify|extract
    tier: Mapped[str] = mapped_column(String(64))
    model: Mapped[str] = mapped_column(String(200))
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class Event(Base):
    """Append-only audit trail: who did what to which document, and when. Deliberately no
    foreign key, so the history of a deleted document survives."""

    __tablename__ = "events"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int | None] = mapped_column(Integer, index=True)
    at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    actor: Mapped[str] = mapped_column(String(200), default="system")
    action: Mapped[str] = mapped_column(String(32))  # received|processed|failed|qa_audit|approved|rejected|...
    detail: Mapped[str | None] = mapped_column(Text)


def log_event(s, document_id: int | None, action: str, detail: str | None = None, actor: str = "system") -> None:
    s.add(Event(document_id=document_id, action=action, detail=(detail or "")[:2000] or None, actor=actor))


_engine = None
_Session = None


def engine():
    global _engine, _Session
    if _engine is None:
        url = get_settings().database_url
        kw = {"pool_pre_ping": True}
        if url.startswith("sqlite"):
            kw["connect_args"] = {"check_same_thread": False}
        _engine = create_engine(url, **kw)
        _Session = sessionmaker(_engine, expire_on_commit=False)
    return _engine


def init_db() -> None:
    """Idempotent. API, workers and the email poller may all start at once, so on Postgres
    schema creation is serialised with an advisory lock. (Use Alembic once the schema evolves.)"""
    eng = engine()
    with eng.begin() as conn:
        if eng.dialect.name == "postgresql":
            conn.execute(text("SELECT pg_advisory_xact_lock(7337001)"))
        Base.metadata.create_all(conn)
        _add_missing_columns(conn)


def _add_missing_columns(conn) -> None:
    """Additive-only migration: columns added in newer versions are created on old databases.
    Enough for nullable / defaulted columns; anything else needs Alembic."""
    insp = inspect(conn)
    for table in Base.metadata.sorted_tables:
        have = {c["name"] for c in insp.get_columns(table.name)}
        for col in table.columns:
            if col.name in have:
                continue
            ddl = f"ALTER TABLE {table.name} ADD COLUMN {col.name} {col.type.compile(conn.dialect)}"
            if col.server_default is not None:
                ddl += f" DEFAULT '{col.server_default.arg}'"
            conn.execute(text(ddl))


@contextmanager
def session():
    engine()
    s = _Session()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def month_spend(s) -> float:
    start = utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    v = s.query(func.coalesce(func.sum(SpendLedger.cost_usd), 0.0)).filter(SpendLedger.created_at >= start).scalar()
    return float(v or 0.0)
