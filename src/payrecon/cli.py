"""Command line interface.

payrecon scan exports/ --out out
payrecon match out/payments.csv invoices.csv --out out
payrecon report out/payments.csv invoices.csv --out out/report.xlsx
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from . import __version__
from .export import write_matches, write_payments, write_report, write_unpaid
from .matcher import reconcile
from .models import Match
from .providers import PayreconError, parse_invoices, parse_payments, read_payments


def _print_summary(matches: list[Match], unpaid: list[Match] | list) -> None:
    counts = Counter(match.status for match in matches)
    for status in (
        "matched",
        "review",
        "unmatched",
        "duplicate",
        "refunded",
        "chargeback",
        "failed",
    ):
        if counts.get(status):
            print(f"  {status:<11} {counts[status]}")
    if unpaid:
        total = round(sum(invoice.amount for invoice in unpaid), 2)
        print(f"  unpaid invoices {len(unpaid)} ({total:,.2f})")


def _cmd_scan(args: argparse.Namespace) -> int:
    payments, skipped = parse_payments(Path(args.source), provider=args.provider)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    target = out / "payments.csv"
    write_payments(payments, target)

    if args.json:
        print(json.dumps([payment.model_dump(mode="json") for payment in payments], indent=2))
        return 0

    by_provider = Counter(payment.provider for payment in payments)
    print(f"{target}: {len(payments)} payments")
    for provider, count in sorted(by_provider.items()):
        print(f"  {provider:<13} {count}")
    if skipped:
        print(f"  skipped rows  {skipped}")
    return 0


def _load_payments(path: str):
    source = Path(path)
    if source.is_dir():
        return parse_payments(source)[0]
    return read_payments(source)


def _cmd_match(args: argparse.Namespace) -> int:
    payments = _load_payments(args.payments)
    invoices = parse_invoices(Path(args.invoices))
    matches, unpaid = reconcile(payments, invoices)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    write_matches(matches, out / "matches.csv")
    write_unpaid(unpaid, out / "unpaid.csv")

    print(f"{out / 'matches.csv'}: {len(matches)} payments")
    _print_summary(matches, unpaid)
    if args.strict and (unpaid or any(match.status == "review" for match in matches)):
        return 1
    return 0


def _cmd_report(args: argparse.Namespace) -> int:
    payments = _load_payments(args.payments)
    invoices = parse_invoices(Path(args.invoices))
    matches, unpaid = reconcile(payments, invoices)

    target = Path(args.out)
    if target.is_dir() or target.suffix.lower() != ".xlsx":
        target = target / "payrecon.xlsx"
    write_report(matches, unpaid, target)

    print(f"{target}: {len(matches)} payments, {len(unpaid)} unpaid invoices")
    _print_summary(matches, unpaid)
    if args.strict and (unpaid or any(match.status == "review" for match in matches)):
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="payrecon",
        description="Reconcile payment processor exports against invoices, offline.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    scan = sub.add_parser("scan", help="read processor exports into payments.csv")
    scan.add_argument("source", help="CSV file or folder of CSV exports")
    scan.add_argument("--out", default="out", help="output folder (default: out)")
    scan.add_argument("--provider", choices=["stripe", "mercadopago", "wompi", "generic"])
    scan.add_argument("--json", action="store_true", help="print the payments as JSON")
    scan.set_defaults(func=_cmd_scan)

    match = sub.add_parser("match", help="link payments to invoices")
    match.add_argument("payments", help="payments.csv from scan, or a folder of exports")
    match.add_argument("invoices", help="CSV with invoice_id and amount")
    match.add_argument("--out", default="out", help="output folder (default: out)")
    match.add_argument("--strict", action="store_true", help="exit 1 when something needs review")
    match.set_defaults(func=_cmd_match)

    report = sub.add_parser("report", help="write the XLSX workbook")
    report.add_argument("payments", help="payments.csv from scan, or a folder of exports")
    report.add_argument("invoices", help="CSV with invoice_id and amount")
    report.add_argument("--out", default="out/report.xlsx", help="XLSX file or folder")
    report.add_argument("--strict", action="store_true", help="exit 1 when something needs review")
    report.set_defaults(func=_cmd_report)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except PayreconError as error:
        print(f"payrecon: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
