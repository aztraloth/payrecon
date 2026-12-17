"""Data models shared by the parsers, the matcher and the exporters."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel


class Payment(BaseModel):
    """One charge reported by a payment processor."""

    provider: str
    payment_id: str
    paid_on: date | None = None
    gross: float
    fee: float = 0.0
    net: float
    currency: str = ""
    status: str = "succeeded"
    reference: str | None = None
    payer: str | None = None
    description: str | None = None
    duplicate_of: str | None = None


class Invoice(BaseModel):
    """One invoice that should have been paid."""

    invoice_id: str
    issued_on: date | None = None
    counterparty: str = ""
    amount: float
    currency: str = ""
    reference: str | None = None


class Match(BaseModel):
    """A payment linked (or not) to an invoice, with the reason why."""

    payment: Payment
    invoice: Invoice | None = None
    score: int = 0
    status: str = "unmatched"  # "matched" | "review" | "unmatched"
    reason: str = ""
    difference: float | None = None
