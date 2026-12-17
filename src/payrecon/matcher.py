"""Link payments to invoices and say how sure we are.

Matching is a scoring problem, not an equality test. A payment can carry the
invoice number in its reference (almost certain), or only the same amount and
a similar name (worth a look), or nothing at all (unmatched).

Pairs are assigned greedily from the highest score down, so one invoice cannot
absorb two payments and a payment cannot pay two invoices.
"""

from __future__ import annotations

from collections import Counter

from .models import Invoice, Match, Payment
from .money import normalize_ref, similarity

# A pair needs this score to be assigned automatically.
MATCHED = 80
# Below this the pair is not even worth showing.
REVIEW = 45

# Payments that did not really put money in the account.
NOT_MONEY = {"refunded", "chargeback", "failed", "pending"}


def _same_amount(left: float, right: float) -> bool:
    return abs(left - right) <= 0.01


def _close_amount(left: float, right: float) -> bool:
    if right == 0:
        return False
    return abs(left - right) / abs(right) <= 0.02


def score(payment: Payment, invoice: Invoice) -> tuple[int, str]:
    """Score a payment/invoice pair from 0 to 100 and explain it."""
    points = 0
    reasons: list[str] = []

    payment_ref = normalize_ref(payment.reference)
    invoice_ref = normalize_ref(invoice.reference)
    invoice_id = normalize_ref(invoice.invoice_id)

    if payment_ref and payment_ref in {invoice_ref, invoice_id}:
        points += 60
        reasons.append("reference")
    elif invoice_ref and payment_ref and payment_ref in invoice_ref:
        points += 45
        reasons.append("reference part")

    if _same_amount(payment.gross, invoice.amount):
        points += 30
        reasons.append("amount")
    elif _close_amount(payment.gross, invoice.amount):
        points += 15
        reasons.append("amount within 2%")

    different_currency = False
    if payment.currency and invoice.currency:
        if payment.currency.upper() == invoice.currency.upper():
            points += 5
            reasons.append("currency")
        else:
            points -= 40
            different_currency = True
            reasons.append("different currency")

    name_score = similarity(payment.payer, invoice.counterparty)
    if name_score >= 0.85:
        points += 20
        reasons.append("payer")
    elif name_score >= 0.6:
        points += 10
        reasons.append("payer similar")

    if payment.paid_on and invoice.issued_on:
        gap = (payment.paid_on - invoice.issued_on).days
        if 0 <= gap <= 60:
            points += 10
            reasons.append("date")
        elif gap < 0:
            points -= 20
            reasons.append("paid before issue")

    value = max(0, min(100, points))
    if different_currency:
        value = min(value, 60)
    return value, ", ".join(reasons) or "no signal"


def find_duplicates(payments: list[Payment]) -> list[str]:
    """Return one note per repeated payment id, and mark the copies."""
    seen: dict[tuple[str, str], Payment] = {}
    notes: list[str] = []
    for payment in payments:
        key = (payment.provider, payment.payment_id)
        first = seen.get(key)
        if first is None:
            seen[key] = payment
            continue
        payment.duplicate_of = first.payment_id
        notes.append(f"{payment.provider} {payment.payment_id} appears twice")
    return notes


def reconcile(
    payments: list[Payment], invoices: list[Invoice]
) -> tuple[list[Match], list[Invoice]]:
    """Assign payments to invoices. Returns the matches and the unpaid invoices."""
    find_duplicates(payments)

    candidates: list[tuple[int, int, int, str]] = []
    for payment_index, payment in enumerate(payments):
        if payment.duplicate_of or payment.status in {"failed", "pending"}:
            continue
        for invoice_index, invoice in enumerate(invoices):
            value, reason = score(payment, invoice)
            if value >= REVIEW:
                candidates.append((value, payment_index, invoice_index, reason))

    candidates.sort(key=lambda item: (-item[0], item[1], item[2]))

    by_payment: dict[int, tuple[int, str, int]] = {}
    taken: set[int] = set()
    for value, payment_index, invoice_index, reason in candidates:
        if payment_index in by_payment or invoice_index in taken:
            continue
        by_payment[payment_index] = (value, reason, invoice_index)
        taken.add(invoice_index)

    matches: list[Match] = []
    for payment_index, payment in enumerate(payments):
        if payment_index in by_payment:
            value, reason, invoice_index = by_payment[payment_index]
            invoice = invoices[invoice_index]
            status = "matched" if value >= MATCHED else "review"
            matches.append(
                Match(
                    payment=payment,
                    invoice=invoice,
                    score=value,
                    status=status,
                    reason=reason,
                    difference=round(payment.gross - invoice.amount, 2),
                )
            )
            continue

        status = "duplicate" if payment.duplicate_of else "unmatched"
        reason = "duplicate of an earlier row" if payment.duplicate_of else ""
        if payment.status in NOT_MONEY:
            status = payment.status
            reason = reason or f"payment is {payment.status}"
        matches.append(Match(payment=payment, status=status, reason=reason))

    unpaid = [invoice for index, invoice in enumerate(invoices) if index not in taken]
    return matches, unpaid


def totals(matches: list[Match]) -> dict[str, float]:
    """Money per status, useful for the summary sheet."""
    counts = Counter(match.status for match in matches)
    gross: dict[str, float] = {}
    for match in matches:
        gross[match.status] = round(gross.get(match.status, 0.0) + match.payment.gross, 2)
    summary = {f"count_{status}": float(count) for status, count in counts.items()}
    summary.update({f"gross_{status}": value for status, value in gross.items()})
    return summary
