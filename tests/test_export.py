from __future__ import annotations

from pathlib import Path

from openpyxl import load_workbook

from payrecon.export import write_matches, write_payments, write_report, write_unpaid
from payrecon.matcher import reconcile
from payrecon.providers import parse_invoices, parse_payments

SAMPLES = Path(__file__).resolve().parents[1] / "samples"


def test_write_payments_csv(tmp_path: Path) -> None:
    payments, _ = parse_payments(SAMPLES / "exports" / "stripe_export.csv")
    target = tmp_path / "payments.csv"
    write_payments(payments, target)

    header = target.read_text(encoding="utf-8-sig").splitlines()[0]
    assert header.startswith("provider,payment_id,paid_on,gross,fee,net")
    assert len(target.read_text(encoding="utf-8").strip().splitlines()) == 7


def test_write_matches_and_unpaid(tmp_path: Path) -> None:
    payments, _ = parse_payments(SAMPLES / "exports")
    invoices = parse_invoices(SAMPLES / "invoices.csv")
    matches, unpaid = reconcile(payments, invoices)

    write_matches(matches, tmp_path / "matches.csv")
    write_unpaid(unpaid, tmp_path / "unpaid.csv")

    assert "result" in (tmp_path / "matches.csv").read_text(encoding="utf-8").splitlines()[0]
    assert "INV-1006" in (tmp_path / "unpaid.csv").read_text(encoding="utf-8")


def test_report_has_all_sheets(tmp_path: Path) -> None:
    payments, _ = parse_payments(SAMPLES / "exports")
    invoices = parse_invoices(SAMPLES / "invoices.csv")
    matches, unpaid = reconcile(payments, invoices)

    target = tmp_path / "report.xlsx"
    write_report(matches, unpaid, target)

    workbook = load_workbook(target)
    assert workbook.sheetnames == ["Summary", "Payments", "Matches", "Unpaid", "Issues"]

    summary = workbook["Summary"]
    assert summary["A1"].value == "Result"
    rows = [row for row in summary.iter_rows(min_row=2, values_only=True) if row[0]]
    results = {row[0]: row[1] for row in rows}
    matching = {(row[0], row[3]): row[1] for row in rows}
    assert matching[("matched", "EUR")] == 2
    assert matching[("matched", "COP")] == 1
    assert results["Invoices unpaid"] == 1
    assert ("Unpaid EUR", 1, 199.5) in [row[:3] for row in rows]

    issues = workbook["Issues"]
    issue_ids = {row[1] for row in issues.iter_rows(min_row=2, values_only=True)}
    assert "ch_3Px904" in issue_ids
    assert "ch_3Px901" not in issue_ids


def test_report_creates_parent_folder(tmp_path: Path) -> None:
    payments, _ = parse_payments(SAMPLES / "exports" / "mercadopago_export.csv")
    target = tmp_path / "nested" / "out" / "report.xlsx"
    write_report(*reconcile(payments, []), target)
    assert target.exists()
