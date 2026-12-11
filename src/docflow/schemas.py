"""Pydantic schemas per document type.

These classes are the contract with the ERP. The same class is used for:
  * the JSON schema we hand to the model for constrained decoding,
  * parsing/validating the model output,
  * the review form in the UI (field order and labels come from here),
  * the export payload.

To add a document type (contract, insurance claim, KYC ID): add a model, register it
in REGISTRY, add rules in validation.py. Nothing else changes.
"""
from __future__ import annotations

import copy
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

DocType = Literal["invoice", "receipt", "purchase_order", "delivery_note", "other"]
DOC_TYPES: list[str] = ["invoice", "receipt", "purchase_order", "delivery_note", "other"]

DATE = "Date as YYYY-MM-DD. null if absent."
MONEY = "Plain number, no currency symbol, '.' decimal separator (e.g. 1234.5). null if absent."


class _Strict(BaseModel):
    model_config = ConfigDict(extra="ignore")


class LineItem(_Strict):
    description: str | None = Field(None, description="Item description as printed")
    quantity: float | None = Field(None, description="Quantity. null if not printed")
    unit_price: float | None = Field(None, description="Net unit price. " + MONEY)
    vat_rate: float | None = Field(None, description="VAT/tax percent for this line, e.g. 19 for 19%. null if absent")
    amount: float | None = Field(None, description="Line total as printed. " + MONEY)


class Invoice(_Strict):
    vendor_name: str | None = Field(None, description="Legal name of the company issuing the invoice")
    vendor_address: str | None = Field(None, description="Vendor postal address, single line")
    vendor_vat_id: str | None = Field(None, description="Vendor VAT / tax ID exactly as printed, e.g. DE123456789")
    vendor_iban: str | None = Field(None, description="Vendor IBAN for payment, no spaces")
    payment_reference: str | None = Field(
        None, description="Structured payment reference exactly as printed (RF creditor reference, Swiss 27-digit "
                          "QR reference, Verwendungszweck). null if absent")
    customer_name: str | None = Field(None, description="Name of the billed customer")
    invoice_number: str | None = Field(None, description="Invoice number / Rechnungsnummer exactly as printed")
    invoice_date: str | None = Field(None, description="Invoice issue date. " + DATE)
    due_date: str | None = Field(None, description="Payment due date. " + DATE)
    po_number: str | None = Field(None, description="Customer purchase order reference if printed")
    currency: str | None = Field(None, description="ISO 4217 code, e.g. EUR, USD, GBP")
    line_items: list[LineItem] = Field(default_factory=list, description="Every line item row in order")
    subtotal: float | None = Field(None, description="Net total before tax. " + MONEY)
    tax_amount: float | None = Field(None, description="Total VAT/tax amount. " + MONEY)
    total: float | None = Field(None, description="Gross amount due including tax. " + MONEY)


class ReceiptItem(_Strict):
    description: str | None = None
    quantity: float | None = None
    amount: float | None = Field(None, description=MONEY)


class Receipt(_Strict):
    """Compatible with SROIE (company/address/date/total) and CORD (items, totals)."""

    vendor_name: str | None = Field(None, description="Store / company name")
    vendor_address: str | None = Field(None, description="Store address, single line")
    date: str | None = Field(None, description="Purchase date. " + DATE)
    currency: str | None = Field(None, description="ISO 4217 code if inferable, else null")
    line_items: list[ReceiptItem] = Field(default_factory=list)
    subtotal: float | None = Field(None, description=MONEY)
    tax_amount: float | None = Field(None, description=MONEY)
    total: float | None = Field(None, description="Final amount paid. " + MONEY)


class POLine(_Strict):
    sku: str | None = None
    description: str | None = None
    quantity: float | None = None
    unit_price: float | None = Field(None, description=MONEY)
    amount: float | None = Field(None, description=MONEY)


class PurchaseOrderDoc(_Strict):
    po_number: str | None = None
    order_date: str | None = Field(None, description=DATE)
    buyer_name: str | None = None
    vendor_name: str | None = None
    currency: str | None = None
    line_items: list[POLine] = Field(default_factory=list)
    total: float | None = Field(None, description=MONEY)


class DNLine(_Strict):
    sku: str | None = None
    description: str | None = None
    quantity: float | None = None


class DeliveryNote(_Strict):
    delivery_note_number: str | None = None
    delivery_date: str | None = Field(None, description=DATE)
    po_number: str | None = None
    vendor_name: str | None = None
    ship_to: str | None = None
    line_items: list[DNLine] = Field(default_factory=list)


class Other(_Strict):
    title: str | None = Field(None, description="Short title of the document")
    summary: str | None = Field(None, description="One-sentence summary")


class Classification(_Strict):
    doc_type: DocType
    confidence: float = Field(description="0..1, your confidence in doc_type")


REGISTRY: dict[str, type[BaseModel]] = {
    "invoice": Invoice,
    "receipt": Receipt,
    "purchase_order": PurchaseOrderDoc,
    "delivery_note": DeliveryNote,
    "other": Other,
}

# Fields that must be confidently extracted for straight-through processing.
CRITICAL: dict[str, list[str]] = {
    "invoice": ["vendor_name", "invoice_number", "invoice_date", "currency", "total"],
    "receipt": ["vendor_name", "date", "total"],
    "purchase_order": ["po_number", "vendor_name", "total"],
    "delivery_note": ["delivery_note_number", "po_number"],
    "other": [],
}


# Not always printed (US vendors have no IBAN), but when present they move money or
# commit spend, so a low-confidence value must never go straight through.
CRITICAL_IF_PRESENT: dict[str, list[str]] = {
    "invoice": ["vendor_iban", "po_number"],
    "receipt": [],
    "purchase_order": [],
    "delivery_note": [],
    "other": [],
}


def strict_json_schema(model: type[BaseModel]) -> dict:
    """Pydantic schema -> schema accepted by OpenAI strict mode, vLLM (xgrammar/outlines)
    and Ollama: refs inlined, every property required (nullable instead of optional),
    additionalProperties false, no defaults."""
    raw = model.model_json_schema()
    defs = raw.pop("$defs", {})

    def walk(node):
        if isinstance(node, dict):
            if "$ref" in node:
                return walk(copy.deepcopy(defs[node["$ref"].split("/")[-1]]))
            node = {k: walk(v) for k, v in node.items() if k not in ("default", "title")}
            if node.get("type") == "object" and "properties" in node:
                node["required"] = list(node["properties"].keys())
                node["additionalProperties"] = False
            return node
        if isinstance(node, list):
            return [walk(x) for x in node]
        return node

    return walk(raw)


def field_order(doc_type: str) -> list[str]:
    return list(REGISTRY[doc_type].model_fields.keys())
