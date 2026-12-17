from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from payrecon.providers import (
    PayreconError,
    detect_provider,
    normalize_status,
    parse_invoices,
    parse_payments,
    read_rows,
)

SAMPLES = Path(__file__).resolve().parents[1] / "samples"


def test_detect_provider_from_headers() -> None:
    rows = read_rows(SAMPLES / "exports" / "stripe_export.csv")
    assert detect_provider(list(rows[0])) == "stripe"

    rows = read_rows(SAMPLES / "exports" / "mercadopago_export.csv")
    assert detect_provider(list(rows[0])) == "mercadopago"


def test_parse_stripe_export() -> None:
    payments, skipped = parse_payments(SAMPLES / "exports" / "stripe_export.csv")
    assert skipped == 0
    assert len(payments) == 6

    first = payments[0]
    assert first.provider == "stripe"
    assert first.payment_id == "ch_3Px901"
    assert first.paid_on == date(2026, 9, 2)
    assert first.gross == pytest.approx(121.0)
    assert first.fee == pytest.approx(3.81)
    assert first.net == pytest.approx(117.19)
    assert first.currency == "EUR"
    assert first.status == "succeeded"
    assert first.reference == "ORD-1001"
    assert first.payer == "ACME Utilities SL"


def test_parse_mercadopago_export_with_semicolons_and_commas() -> None:
    payments, skipped = parse_payments(SAMPLES / "exports" / "mercadopago_export.csv")
    assert skipped == 0
    assert len(payments) == 3

    first = payments[0]
    assert first.provider == "mercadopago"
    assert first.payment_id == "900123456"
    assert first.paid_on == date(2026, 9, 4)
    assert first.gross == pytest.approx(450000.0)
    assert first.fee == pytest.approx(15750.0)
    assert first.net == pytest.approx(434250.0)
    assert first.currency == "COP"
    assert first.status == "succeeded"


def test_parse_folder_reads_every_export() -> None:
    payments, _ = parse_payments(SAMPLES / "exports")
    providers = {payment.provider for payment in payments}
    assert {"stripe", "mercadopago"} <= providers
    assert len(payments) == 9


def test_parse_invoices() -> None:
    invoices = parse_invoices(SAMPLES / "invoices.csv")
    assert len(invoices) == 6
    assert invoices[0].invoice_id == "INV-1001"
    assert invoices[0].issued_on == date(2026, 9, 1)
    assert invoices[0].counterparty == "ACME Utilities SL"
    assert invoices[1].amount == pytest.approx(450000.0)
    assert invoices[1].currency == "COP"


def test_missing_required_column(tmp_path: Path) -> None:
    broken = tmp_path / "broken.csv"
    broken.write_text("fecha,importe\n2026-09-01,10\n", encoding="utf-8")
    with pytest.raises(PayreconError):
        parse_payments(broken, provider="stripe")


def test_empty_folder(tmp_path: Path) -> None:
    with pytest.raises(PayreconError):
        parse_payments(tmp_path)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Aprobado", "succeeded"),
        ("paid", "succeeded"),
        ("REEMBOLSADO", "refunded"),
        ("contracargo", "chargeback"),
        ("pendiente", "pending"),
        ("", "succeeded"),
    ],
)
def test_normalize_status(raw: str, expected: str) -> None:
    assert normalize_status(raw) == expected
