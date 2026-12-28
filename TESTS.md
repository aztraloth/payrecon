# Tests

48 tests in 5 files, plus the linter and the formatter check. Everything runs
offline; the sample exports in `samples/` are invented.

## How to run

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\ruff.exe check src tests
.\.venv\Scripts\ruff.exe format --check src tests
```

Or with `uv`: `uv run --extra dev pytest -q`.

## What CI runs

`.github/workflows/ci.yml` runs on every push to `main`, every pull request and
on manual dispatch (`workflow_dispatch`):

- **OS**: `ubuntu-latest`, `windows-latest`
- **Python**: 3.11, 3.13, 3.14
- **Steps**: `ruff check src tests`, `ruff format --check src tests`,
  `pytest -q`

## Test list

### `tests/test_matcher.py` (10 tests)

| Test | What it proves |
| --- | --- |
| `test_full_agreement_scores_matched` | Payment that agrees on reference, amount, currency, name and date reaches `MATCHED` and the reason lists reference and amount. |
| `test_amount_and_name_without_reference_is_review` | Amount + name without reference lands in `REVIEW` (45 ≤ score < 80), never auto-matched. |
| `test_different_currency_never_auto_matches` | A different currency penalises the score and the reason says `different currency`; it cannot reach `MATCHED`. |
| `test_paid_before_issue_loses_points` | A payment dated before the invoice scores lower than one after the issue date. |
| `test_unrelated_payment_has_no_signal` | A payment with a different amount, payer and no reference scores below `REVIEW` with a reason. |
| `test_reconcile_sample_exports` | End to end on the bundled samples: matched (Stripe + MercadoPago), review, unmatched, refunded, duplicate, and `INV-1006` reported as the only unpaid invoice. |
| `test_duplicate_payment_is_flagged_once` | A repeated `(provider, payment_id)` is flagged as `duplicate` once and points at the original. |
| `test_one_invoice_takes_one_payment` | With two payments for one invoice, one is review and the other is unmatched: no double assignment. |
| `test_pending_payment_is_not_assigned` | A pending payment keeps its own status and leaves the invoice unpaid. |
| `test_difference_reported` | Paid amount − invoice amount is reported (e.g. 120 − 121 = −1). |

### `tests/test_providers.py` (13 tests)

| Test | What it proves |
| --- | --- |
| `test_detect_provider_from_headers` | Stripe, MercadoPago and Wompi exports are recognised by their column names. |
| `test_parse_stripe_export` | Stripe CSV is normalised to the common payment model (id, date, gross, fee, net, currency, reference, payer). |
| `test_parse_mercadopago_export_with_semicolons_and_commas` | MercadoPago files with `;` and `1.234,56` amounts are parsed correctly. |
| `test_parse_folder_reads_every_export` | Scanning a folder reads every export in it, whatever the provider. |
| `test_parse_invoices` | Invoice CSV is read with date, amount, currency, counterparty and reference. |
| `test_missing_required_column` | An export without a required column fails with a clear error. |
| `test_empty_folder` | An empty folder fails cleanly instead of returning nothing. |
| `test_normalize_status` | Provider statuses map to paid / pending / refunded / chargeback / failed. |

### `tests/test_money.py` (17 tests)

| Test | What it proves |
| --- | --- |
| `test_parse_amount` | Amounts with currency symbols, thousands separators and comma decimals are parsed (parametrized). |
| `test_parse_amount_rejects_noise` | `""`, `-`, `--`, `abc`, `None` raise `ValueError` instead of becoming 0. |
| `test_parse_date_formats` | ISO and day-first dates are parsed. |
| `test_fold_and_similarity` | Names are folded (accents, case, punctuation) and compared: `Librería Faro` vs `libreria faro` = 1.0. |
| `test_normalize_ref` | References compare without case or separators: `ORD-1001` = `ord 1001` → `ord1001`. |

### `tests/test_export.py` (4 tests)

| Test | What it proves |
| --- | --- |
| `test_write_payments_csv` | `payments.csv` has the expected header and one row per Stripe payment, UTF-8 with BOM. |
| `test_write_matches_and_unpaid` | `matches.csv` carries the result column and `unpaid.csv` lists `INV-1006`. |
| `test_report_has_all_sheets` | Workbook has `Summary`, `Payments`, `Matches`, `Unpaid`, `Issues`; Summary groups matched by currency (2 EUR, 1 COP), shows 1 unpaid EUR invoice of 199.5 and lists the chargeback in Issues, not the matched charge. |
| `test_report_creates_parent_folder` | Writing to a nested path creates the missing folders. |

### `tests/test_cli.py` (4 tests)

| Test | What it proves |
| --- | --- |
| `test_scan_then_match_then_report` | The three commands chained produce `payments.csv`, `matches.csv`, `unpaid.csv` and `report.xlsx` with `Summary` first. |
| `test_scan_json` | `scan --json` prints the normalised payments as JSON. |
| `test_strict_exits_non_zero_when_something_is_unpaid` | `match --strict` exits 1 when an invoice is unpaid. |
| `test_missing_file_reports_error` | A missing file exits 2 with a `payrecon:` message on stderr. |

## Manual checks

| Command | Expected |
| --- | --- |
| `payrecon scan samples/exports --out out` | `out/payments.csv: 9 payments` (mercadopago 3, stripe 6). |
| `payrecon match out/payments.csv samples/invoices.csv --out out` | `out/matches.csv: 9 payments` with matched 3, review 2, unmatched 2, duplicate 1, refunded 1; 1 unpaid invoice (199.50). |
| `payrecon report out/payments.csv samples/invoices.csv --out out/report.xlsx` | `out/report.xlsx` with 5 sheets. |
