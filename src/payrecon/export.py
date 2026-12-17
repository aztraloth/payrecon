"""Write the reconciliation to CSV and to a workbook a person can read.

The workbook has a summary, one row per payment, one row per match, the
invoices nobody paid, and an issues sheet with everything that needs a human.
"""

from __future__ import annotations

import csv
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .models import Invoice, Match, Payment

HEADER_FILL = PatternFill("solid", fgColor="1F3864")
HEADER_FONT = Font(color="FFFFFF", bold=True)
WARN_FILL = PatternFill("solid", fgColor="FCE4D6")

PAYMENT_HEADERS = [
    "provider",
    "payment_id",
    "paid_on",
    "gross",
    "fee",
    "net",
    "currency",
    "status",
    "reference",
    "payer",
    "description",
    "duplicate_of",
]

MATCH_HEADERS = [
    "provider",
    "payment_id",
    "paid_on",
    "gross",
    "currency",
    "status",
    "invoice_id",
    "counterparty",
    "invoice_amount",
    "score",
    "result",
    "difference",
    "reason",
]

UNPAID_HEADERS = ["invoice_id", "issued_on", "counterparty", "amount", "currency", "reference"]

ISSUE_HEADERS = ["provider", "payment_id", "paid_on", "gross", "status", "result", "reason"]


def _write_csv(path: Path, headers: list[str], rows: list[list[object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow(headers)
        writer.writerows(rows)


def payment_row(payment: Payment) -> list[object]:
    return [
        payment.provider,
        payment.payment_id,
        payment.paid_on.isoformat() if payment.paid_on else "",
        payment.gross,
        payment.fee,
        payment.net,
        payment.currency,
        payment.status,
        payment.reference or "",
        payment.payer or "",
        payment.description or "",
        payment.duplicate_of or "",
    ]


def match_row(match: Match) -> list[object]:
    invoice = match.invoice
    return [
        match.payment.provider,
        match.payment.payment_id,
        match.payment.paid_on.isoformat() if match.payment.paid_on else "",
        match.payment.gross,
        match.payment.currency,
        match.payment.status,
        invoice.invoice_id if invoice else "",
        invoice.counterparty if invoice else "",
        invoice.amount if invoice else "",
        match.score,
        match.status,
        match.difference if match.difference is not None else "",
        match.reason,
    ]


def unpaid_row(invoice: Invoice) -> list[object]:
    return [
        invoice.invoice_id,
        invoice.issued_on.isoformat() if invoice.issued_on else "",
        invoice.counterparty,
        invoice.amount,
        invoice.currency,
        invoice.reference or "",
    ]


def write_payments(payments: list[Payment], path: Path) -> None:
    _write_csv(path, PAYMENT_HEADERS, [payment_row(payment) for payment in payments])


def write_matches(matches: list[Match], path: Path) -> None:
    _write_csv(path, MATCH_HEADERS, [match_row(match) for match in matches])


def write_unpaid(invoices: list[Invoice], path: Path) -> None:
    _write_csv(path, UNPAID_HEADERS, [unpaid_row(invoice) for invoice in invoices])


def _sheet(workbook: Workbook, title: str, headers: list[str], rows: list[list[object]]) -> None:
    sheet = workbook.create_sheet(title)
    sheet.append(headers)
    for cell in sheet[1]:
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for row in rows:
        sheet.append(row)

    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    for index, header in enumerate(headers, start=1):
        width = (
            max(len(str(header)), *(len(str(row[index - 1])) for row in rows))
            if rows
            else len(header)
        )
        sheet.column_dimensions[get_column_letter(index)].width = min(42, max(10, width + 2))


def _summary_rows(matches: list[Match], unpaid: list[Invoice]) -> list[list[object]]:
    buckets: dict[tuple[str, str], list[float]] = {}
    for match in matches:
        key = (match.status, match.payment.currency or "")
        bucket = buckets.setdefault(key, [0, 0.0])
        bucket[0] += 1
        bucket[1] = round(bucket[1] + match.payment.gross, 2)

    order = [
        "matched",
        "review",
        "unmatched",
        "duplicate",
        "refunded",
        "chargeback",
        "pending",
        "failed",
    ]
    rows: list[list[object]] = [["Result", "Payments", "Gross", "Currency"]]
    for status in order:
        for (state, currency), (count, gross) in sorted(buckets.items()):
            if state == status:
                rows.append([status, int(count), gross, currency])
    rows.append([])
    rows.append(["Invoices linked", sum(1 for match in matches if match.invoice is not None)])
    rows.append(["Invoices unpaid", len(unpaid)])

    unpaid_by_currency: dict[str, list[float]] = {}
    for invoice in unpaid:
        bucket = unpaid_by_currency.setdefault(invoice.currency or "", [0, 0.0])
        bucket[0] += 1
        bucket[1] = round(bucket[1] + invoice.amount, 2)
    for currency, (count, amount) in sorted(unpaid_by_currency.items()):
        rows.append([f"Unpaid {currency}".strip(), int(count), amount, currency])

    return rows


def write_report(matches: list[Match], unpaid: list[Invoice], path: Path) -> None:
    """Build the XLSX workbook with every sheet."""
    workbook = Workbook()
    summary = workbook.active
    summary.title = "Summary"
    for row in _summary_rows(matches, unpaid):
        summary.append(row)
    summary["A1"].font = Font(bold=True, size=14)
    summary.column_dimensions["A"].width = 22
    summary.column_dimensions["B"].width = 12
    summary.column_dimensions["C"].width = 16
    summary.column_dimensions["D"].width = 10

    _sheet(
        workbook,
        "Payments",
        PAYMENT_HEADERS,
        [payment_row(match.payment) for match in matches],
    )
    _sheet(workbook, "Matches", MATCH_HEADERS, [match_row(match) for match in matches])
    _sheet(workbook, "Unpaid", UNPAID_HEADERS, [unpaid_row(invoice) for invoice in unpaid])

    issues = [match for match in matches if match.status != "matched"]
    _sheet(
        workbook,
        "Issues",
        ISSUE_HEADERS,
        [
            [
                match.payment.provider,
                match.payment.payment_id,
                match.payment.paid_on.isoformat() if match.payment.paid_on else "",
                match.payment.gross,
                match.payment.status,
                match.status,
                match.reason,
            ]
            for match in issues
        ],
    )
    if issues:
        sheet = workbook["Issues"]
        for row in sheet.iter_rows(min_row=2):
            for cell in row:
                cell.fill = WARN_FILL

    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(path)
