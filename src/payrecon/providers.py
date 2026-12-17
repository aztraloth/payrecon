"""Read the CSV exports that payment processors give you.

Every processor names its columns differently and some write ``1.234,56``
instead of ``1234.56``. This module hides that: it looks the columns up by a
list of aliases, guesses the provider when it can, and returns the same
``Payment`` objects for all of them.
"""

from __future__ import annotations

import csv
import io
from pathlib import Path

from .models import Invoice, Payment
from .money import fold, parse_amount, parse_date

PROVIDERS = ("stripe", "mercadopago", "wompi", "generic")

ALIASES: dict[str, dict[str, tuple[str, ...]]] = {
    "stripe": {
        "payment_id": ("id", "payment id", "charge id", "balance transaction id"),
        "paid_on": ("created date utc", "created utc", "created", "date"),
        "gross": ("amount", "gross", "gross amount"),
        "fee": ("fee", "fees", "fee amount"),
        "net": ("net", "net amount"),
        "currency": ("currency",),
        "status": ("status", "type"),
        "reference": ("reference", "metadata order id", "order id", "statement descriptor"),
        "payer": ("customer", "customer email", "card name", "name"),
        "description": ("description",),
    },
    "mercadopago": {
        "payment_id": ("id de operacion", "id de pago", "payment id", "id"),
        "paid_on": ("fecha de creacion", "fecha de aprobacion", "fecha", "date created"),
        "gross": ("monto", "importe", "monto bruto", "amount", "valor"),
        "fee": ("comision", "comision de mercado pago", "fee", "cargo"),
        "net": ("monto neto", "importe neto", "neto", "net"),
        "currency": ("moneda", "moneda de la operacion", "currency"),
        "status": ("estado", "estado de la operacion", "status"),
        "reference": ("referencia externa", "external reference", "referencia"),
        "payer": ("pagador", "nombre del pagador", "payer", "cliente"),
        "description": ("descripcion", "concepto", "description"),
    },
    "wompi": {
        "payment_id": ("id transaccion", "id de transaccion", "transaction id", "id"),
        "paid_on": ("fecha de transaccion", "fecha de creacion", "fecha", "created at"),
        "gross": ("monto", "valor", "amount", "total"),
        "fee": ("comision", "fee"),
        "net": ("monto neto", "neto", "net"),
        "currency": ("moneda", "currency"),
        "status": ("estado", "status"),
        "reference": ("referencia de pago", "referencia", "reference"),
        "payer": ("pagador", "cliente", "customer", "nombre"),
        "description": ("descripcion", "description"),
    },
    "generic": {
        "payment_id": ("payment_id", "payment id", "transaction_id", "id"),
        "paid_on": ("paid_on", "date", "fecha", "created_at"),
        "gross": ("amount", "gross", "total", "monto"),
        "fee": ("fee", "fees", "comision"),
        "net": ("net", "neto"),
        "currency": ("currency", "moneda"),
        "status": ("status", "estado"),
        "reference": ("reference", "ref", "referencia", "order_id"),
        "payer": ("payer", "customer", "customer_name", "cliente", "pagador"),
        "description": ("description", "descripcion", "concepto"),
    },
    "invoices": {
        "invoice_id": (
            "invoice_id",
            "invoice",
            "invoice number",
            "number",
            "numero",
            "factura",
            "id",
        ),
        "issued_on": ("issued_on", "invoice_date", "date", "fecha de emision", "fecha"),
        "counterparty": (
            "counterparty",
            "customer",
            "client",
            "cliente",
            "nombre",
            "tercero",
            "name",
        ),
        "amount": ("amount", "total", "importe", "monto", "valor"),
        "currency": ("currency", "moneda"),
        "reference": ("reference", "ref", "referencia", "order_id", "external_reference"),
    },
}

REQUIRED_PAYMENT = ("payment_id", "gross")
REQUIRED_INVOICE = ("invoice_id", "amount")

_STATUS = {
    "succeeded": "succeeded",
    "paid": "succeeded",
    "approved": "succeeded",
    "aprobado": "succeeded",
    "completed": "succeeded",
    "completado": "succeeded",
    "captured": "succeeded",
    "charge": "succeeded",
    "payment": "succeeded",
    "ok": "succeeded",
    "refunded": "refunded",
    "reembolsado": "refunded",
    "devolucion": "refunded",
    "refund": "refunded",
    "chargeback": "chargeback",
    "contracargo": "chargeback",
    "dispute": "chargeback",
    "disputa": "chargeback",
    "pending": "pending",
    "pendiente": "pending",
    "in_process": "pending",
    "processing": "pending",
    "failed": "failed",
    "rechazado": "failed",
    "declined": "failed",
    "cancelado": "failed",
    "cancelled": "failed",
}


class PayreconError(Exception):
    """A file could not be read as a payment or invoice export."""


def _norm(header: str) -> str:
    return fold(header).replace(" ", "")


def _column_map(headers: list[str], kind: str) -> dict[str, str]:
    lookup: dict[str, str] = {}
    for field, names in ALIASES[kind].items():
        for name in names:
            lookup.setdefault(_norm(name), field)

    mapping: dict[str, str] = {}
    for header in headers:
        field = lookup.get(_norm(header))
        if field and field not in mapping:
            mapping[field] = header
    return mapping


def detect_provider(headers: list[str]) -> str | None:
    """Guess the provider from the column names, or None if unclear.

    Some providers share generic column names like ``id`` and ``amount``, so
    the one whose column set is better covered wins, and a tie means unclear.
    """
    best: str | None = None
    best_score = 0
    tied = False
    for provider in ("stripe", "mercadopago", "wompi"):
        mapping = _column_map(headers, provider)
        if not all(field in mapping for field in REQUIRED_PAYMENT):
            continue
        points = len(mapping)
        if points > best_score:
            best, best_score, tied = provider, points, False
        elif points == best_score:
            tied = True
    return None if tied else best


def _read_text(path: Path) -> str:
    for encoding in ("utf-8-sig", "utf-8", "cp1252"):
        try:
            return path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            continue
    raise PayreconError(f"{path.name}: could not decode the file")


def read_rows(path: Path) -> list[dict[str, str]]:
    """Read a CSV with comma, semicolon or tab, whatever it uses."""
    text = _read_text(path)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel

    rows: list[dict[str, str]] = []
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    for row in reader:
        clean = {
            (key or "").strip(): (value or "").strip()
            for key, value in row.items()
            if key is not None
        }
        if any(clean.values()):
            rows.append(clean)
    return rows


def normalize_status(value: str) -> str:
    text = fold(value).replace(" ", "_")
    if not text:
        return "succeeded"
    if "refund" in text:
        return "refunded"
    if "chargeback" in text or "dispute" in text:
        return "chargeback"
    return _STATUS.get(text, text)


def _payment(row: dict[str, str], mapping: dict[str, str], provider: str) -> Payment:
    def cell(field: str) -> str:
        header = mapping.get(field)
        return row.get(header, "") if header else ""

    payment_id = cell("payment_id")
    if not payment_id:
        raise ValueError("missing payment id")

    gross = parse_amount(cell("gross"))
    fee = parse_amount(cell("fee")) if cell("fee") else 0.0
    net = parse_amount(cell("net")) if cell("net") else round(gross - fee, 2)

    return Payment(
        provider=provider,
        payment_id=payment_id,
        paid_on=parse_date(cell("paid_on"), day_first=provider != "stripe"),
        gross=gross,
        fee=fee,
        net=net,
        currency=cell("currency").upper(),
        status=normalize_status(cell("status")),
        reference=cell("reference") or None,
        payer=cell("payer") or None,
        description=cell("description") or None,
    )


def parse_payments(path: Path, provider: str | None = None) -> tuple[list[Payment], int]:
    """Read one export (or a folder of them). Returns payments and skipped rows."""
    path = Path(path)
    if not path.exists():
        raise PayreconError(f"{path}: file or folder not found")
    files = sorted(path.glob("*.csv")) if path.is_dir() else [path]
    if not files:
        raise PayreconError(f"no CSV files found in {path}")

    payments: list[Payment] = []
    skipped = 0
    for file in files:
        rows = read_rows(file)
        if not rows:
            continue

        headers = list(rows[0].keys())
        chosen = (provider or detect_provider(headers) or "generic").lower()
        if chosen not in ALIASES:
            raise PayreconError(f"unknown provider: {chosen}")

        mapping = _column_map(headers, chosen)
        missing = [field for field in REQUIRED_PAYMENT if field not in mapping]
        if missing:
            raise PayreconError(f"{file.name}: missing column(s): {', '.join(missing)}")

        for row in rows:
            try:
                payments.append(_payment(row, mapping, chosen))
            except (KeyError, ValueError):
                skipped += 1

    if not payments:
        raise PayreconError(f"{path}: no valid payments found")
    return payments, skipped


def read_payments(path: Path) -> list[Payment]:
    """Read the normalised ``payments.csv`` written by ``payrecon scan``."""
    rows = read_rows(path)
    if not rows:
        raise PayreconError(f"{path}: empty file")

    payments: list[Payment] = []
    for row in rows:
        try:
            gross = parse_amount(row["gross"])
            fee = parse_amount(row["fee"]) if row.get("fee") else 0.0
            net = parse_amount(row["net"]) if row.get("net") else round(gross - fee, 2)
            payments.append(
                Payment(
                    provider=(row.get("provider") or "generic").lower(),
                    payment_id=row["payment_id"],
                    paid_on=parse_date(row.get("paid_on"), day_first=False),
                    gross=gross,
                    fee=fee,
                    net=net,
                    currency=(row.get("currency") or "").upper(),
                    status=(row.get("status") or "succeeded").lower(),
                    reference=row.get("reference") or None,
                    payer=row.get("payer") or None,
                    description=row.get("description") or None,
                )
            )
        except (KeyError, ValueError):
            continue

    if not payments:
        raise PayreconError(f"{path}: no valid payments found")
    return payments


def parse_invoices(path: Path) -> list[Invoice]:
    rows = read_rows(Path(path))
    if not rows:
        raise PayreconError(f"{path}: empty file")

    mapping = _column_map(list(rows[0].keys()), "invoices")
    missing = [field for field in REQUIRED_INVOICE if field not in mapping]
    if missing:
        raise PayreconError(f"{path}: missing column(s): {', '.join(missing)}")

    invoices: list[Invoice] = []
    for row in rows:
        try:
            invoice_id = row.get(mapping["invoice_id"], "").strip()
            if not invoice_id:
                continue
            invoices.append(
                Invoice(
                    invoice_id=invoice_id,
                    issued_on=parse_date(row.get(mapping.get("issued_on", ""), "")),
                    counterparty=row.get(mapping.get("counterparty", ""), "").strip(),
                    amount=parse_amount(row.get(mapping["amount"], "")),
                    currency=row.get(mapping.get("currency", ""), "").upper(),
                    reference=row.get(mapping.get("reference", ""), "").strip() or None,
                )
            )
        except (KeyError, ValueError):
            continue

    if not invoices:
        raise PayreconError(f"{path}: no valid invoices found")
    return invoices
