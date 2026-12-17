from __future__ import annotations

from datetime import date

import pytest

from payrecon.money import fold, normalize_ref, parse_amount, parse_date, similarity


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (1234.5, 1234.5),
        ("1234.56", 1234.56),
        ("1.234,56", 1234.56),
        ("1,234.56", 1234.56),
        ("$1,234.56", 1234.56),
        ("  1.234  ", 1234.0),
        ("-45,10", -45.10),
        ("(45,10)", -45.10),
        ("1 234,56", 1234.56),
    ],
)
def test_parse_amount(raw: object, expected: float) -> None:
    assert parse_amount(raw) == pytest.approx(expected)


@pytest.mark.parametrize("raw", ["", "-", "--", "abc", None])
def test_parse_amount_rejects_noise(raw: object) -> None:
    with pytest.raises(ValueError):
        parse_amount(raw)


def test_parse_date_formats() -> None:
    assert parse_date("2026-09-03") == date(2026, 9, 3)
    assert parse_date("03/09/2026") == date(2026, 9, 3)
    assert parse_date("2026-09-03T10:22:00Z") == date(2026, 9, 3)
    assert parse_date("13/09/2026", day_first=False) == date(2026, 9, 13)
    assert parse_date("not a date") is None
    assert parse_date("") is None


def test_fold_and_similarity() -> None:
    assert fold("Clínica  Aurora!") == "clinica aurora"
    assert similarity("Librería Faro", "libreria faro") == 1.0
    assert similarity("Talleres Roble", "Ferretería Centro") < 0.6
    assert similarity(None, "algo") == 0.0


def test_normalize_ref() -> None:
    assert normalize_ref("ORD-1001") == "ord1001"
    assert normalize_ref("ord 1001") == "ord1001"
    assert normalize_ref(None) == ""
