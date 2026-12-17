from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from payrecon.matcher import MATCHED, reconcile, score
from payrecon.models import Invoice, Payment
from payrecon.providers import parse_invoices, parse_payments

SAMPLES = Path(__file__).resolve().parents[1] / "samples"


def make_payment(**overrides: object) -> Payment:
    data: dict[str, object] = {
        "provider": "stripe",
        "payment_id": "ch_1",
        "paid_on": date(2026, 9, 2),
        "gross": 121.0,
        "fee": 3.81,
        "net": 117.19,
        "currency": "EUR",
        "reference": "ORD-1001",
        "payer": "ACME Utilities SL",
    }
    data.update(overrides)
    return Payment(**data)  # type: ignore[arg-type]


def make_invoice(**overrides: object) -> Invoice:
    data: dict[str, object] = {
        "invoice_id": "INV-1001",
        "issued_on": date(2026, 9, 1),
        "counterparty": "ACME Utilities SL",
        "amount": 121.0,
        "currency": "EUR",
        "reference": "ORD-1001",
    }
    data.update(overrides)
    return Invoice(**data)  # type: ignore[arg-type]


def test_full_agreement_scores_matched() -> None:
    value, reason = score(make_payment(), make_invoice())
    assert value >= MATCHED
    assert "reference" in reason
    assert "amount" in reason


def test_amount_and_name_without_reference_is_review() -> None:
    value, _ = score(make_payment(reference=None), make_invoice())
    assert 45 <= value < MATCHED


def test_different_currency_never_auto_matches() -> None:
    value, reason = score(make_payment(currency="COP"), make_invoice())
    assert value < MATCHED
    assert "different currency" in reason


def test_paid_before_issue_loses_points() -> None:
    before, _ = score(make_payment(paid_on=date(2026, 8, 1)), make_invoice())
    after, _ = score(make_payment(), make_invoice())
    assert before < after


def test_unrelated_payment_has_no_signal() -> None:
    value, reason = score(
        make_payment(gross=55.0, reference=None, payer="Particular", paid_on=date(2026, 12, 1)),
        make_invoice(),
    )
    assert value < 45
    assert reason


def test_reconcile_sample_exports() -> None:
    payments, _ = parse_payments(SAMPLES / "exports")
    invoices = parse_invoices(SAMPLES / "invoices.csv")
    matches, unpaid = reconcile(payments, invoices)

    status = {match.payment.payment_id: match.status for match in matches}
    pairs = [(match.payment.payment_id, match.status) for match in matches]

    assert ("ch_3Px903", "matched") in pairs
    assert ("ch_3Px903", "duplicate") in pairs
    assert status["ch_3Px901"] == "matched"
    assert status["900123456"] == "matched"
    assert status["ch_3Px902"] == "review"
    assert status["900123457"] == "review"
    assert status["ch_3Px904"] == "unmatched"
    assert status["ch_3Px905"] == "refunded"

    assert [invoice.invoice_id for invoice in unpaid] == ["INV-1006"]


def test_duplicate_payment_is_flagged_once() -> None:
    payments, _ = parse_payments(SAMPLES / "exports" / "stripe_export.csv")
    matches, _ = reconcile(payments, [])
    duplicates = [match for match in matches if match.status == "duplicate"]
    assert len(duplicates) == 1
    assert duplicates[0].payment.duplicate_of == "ch_3Px903"


def test_one_invoice_takes_one_payment() -> None:
    payments = [
        make_payment(payment_id="a", reference=None),
        make_payment(payment_id="b", reference=None),
    ]
    matches, unpaid = reconcile(payments, [make_invoice()])
    assert unpaid == []
    assert [match.status for match in matches].count("review") == 1
    assert [match.status for match in matches].count("unmatched") == 1


def test_pending_payment_is_not_assigned() -> None:
    matches, unpaid = reconcile([make_payment(status="pending")], [make_invoice()])
    assert matches[0].status == "pending"
    assert len(unpaid) == 1


def test_difference_reported() -> None:
    matches, _ = reconcile([make_payment(gross=120.0, reference=None)], [make_invoice()])
    assert matches[0].difference == pytest.approx(-1.0)
