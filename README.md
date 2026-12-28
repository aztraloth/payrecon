# payrecon

[![CI](https://github.com/aztraloth/payrecon/actions/workflows/ci.yml/badge.svg)](https://github.com/aztraloth/payrecon/actions/workflows/ci.yml)

Reconcile payment processor exports against your invoices, **offline**.

It reads the CSV that Stripe, MercadoPago or Wompi let you download, links each
payment to the invoice it pays, and tells you what does not add up: unpaid
invoices, payments with no invoice, refunds, chargebacks and duplicates.

No API keys, no OAuth, no cloud. The files never leave your machine.

```text
$ payrecon scan samples/exports --out out
out/payments.csv: 9 payments
  mercadopago   3
  stripe        6

$ payrecon match out/payments.csv samples/invoices.csv --out out
out/matches.csv: 9 payments
  matched     3
  review      2
  unmatched   2
  duplicate   1
  refunded    1
  unpaid invoices 1 (199.50)

$ payrecon report out/payments.csv samples/invoices.csv --out out/report.xlsx
out/report.xlsx: 9 payments, 1 unpaid invoices
```

## Why

Closing the month by hand means opening a processor dashboard, exporting a CSV,
and comparing it row by row with the invoice list. Amounts arrive as
`1.234,56`, names with accents, dates in two formats, and the same payment can
appear twice after merging two exports.

This does the comparing and keeps a record of why each pair was accepted, so a
person only looks at the doubtful ones.

## Install

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

## Use

Three commands, one job each.

### scan: normalise the exports

```powershell
payrecon scan samples/exports --out out
payrecon scan samples/exports/stripe_export.csv --provider stripe --json
```

Reads one CSV or a folder of them, guesses the provider from the column names,
and writes `out/payments.csv` with the same columns for all of them. Rows that
cannot be read are counted, not silently dropped.

Supported out of the box: **Stripe**, **MercadoPago**, **Wompi**, and a
`generic` layout for anything else (`--provider generic`).

### match: link payments to invoices

```powershell
payrecon match out/payments.csv samples/invoices.csv --out out
```

The invoice file only needs two columns:

```csv
invoice_id,issued_on,counterparty,amount,currency,reference
INV-1001,2026-09-01,ACME Utilities SL,121.00,EUR,ORD-1001
```

Writes `out/matches.csv` (one row per payment, with the invoice, the score and
the reason) and `out/unpaid.csv` (invoices nobody paid). `--strict` exits with
code 1 when something needs a human, so it can gate a script.

### report: the workbook

```powershell
payrecon report out/payments.csv samples/invoices.csv --out out/report.xlsx
```

Five sheets: **Summary**, **Payments**, **Matches**, **Unpaid** and **Issues**.
The issues sheet highlights, in colour, every row that is not a clean match.

## How a match is decided

Each payment/invoice pair gets points:

| Signal | Points |
| --- | --- |
| Same reference or invoice id | +60 |
| Same amount | +30 |
| Amount within 2 % | +15 |
| Same currency | +5 |
| Similar payer and counterparty name | +20 |
| Payment 0–60 days after the invoice | +10 |
| Different currency | −40, capped below auto-match |
| Paid before the invoice was issued | −20 |

80 or more is a **match**, 45–79 is **review** (a person decides), below 45 the
pair is not shown. Pairs are assigned from the highest score down, so one
invoice never absorbs two payments.

Refunds, chargebacks, failed and pending payments are never auto-matched: they
appear with their own status so they are not counted as money in.

## What it does not do

- It does not call any API. If you want live data, export the CSV.
- It does not do currency conversion. A different currency is a review, not a
  match.
- It does not decide what is correct. It scores and explains; you confirm.
- It does not handle PDFs. Use [`factura-extract`](https://github.com/aztraloth/factura-extract)
  for those and feed the result as invoices.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check src tests
```

The sample exports are invented: names, ids and amounts are made up. There are
48 tests; the full list, with what each test proves, is in
[TESTS.md](TESTS.md).

## License

MIT.
