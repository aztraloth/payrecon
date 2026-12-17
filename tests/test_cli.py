from __future__ import annotations

import json
from pathlib import Path

from openpyxl import load_workbook

from payrecon.cli import main

SAMPLES = Path(__file__).resolve().parents[1] / "samples"


def test_scan_then_match_then_report(tmp_path: Path) -> None:
    assert main(["scan", str(SAMPLES / "exports"), "--out", str(tmp_path)]) == 0
    payments = tmp_path / "payments.csv"
    assert payments.exists()

    invoices = str(SAMPLES / "invoices.csv")
    assert main(["match", str(payments), invoices, "--out", str(tmp_path)]) == 0
    assert (tmp_path / "matches.csv").exists()
    assert (tmp_path / "unpaid.csv").exists()

    target = tmp_path / "report.xlsx"
    assert main(["report", str(payments), invoices, "--out", str(target)]) == 0
    assert target.exists()
    assert load_workbook(target).sheetnames[0] == "Summary"


def test_scan_json(tmp_path: Path, capsys) -> None:
    code = main(
        [
            "scan",
            str(SAMPLES / "exports" / "mercadopago_export.csv"),
            "--json",
            "--out",
            str(tmp_path),
        ]
    )
    assert code == 0
    data = json.loads(capsys.readouterr().out)
    assert data[0]["provider"] == "mercadopago"
    assert data[0]["gross"] == 450000.0


def test_strict_exits_non_zero_when_something_is_unpaid(tmp_path: Path) -> None:
    code = main(
        [
            "match",
            str(SAMPLES / "exports"),
            str(SAMPLES / "invoices.csv"),
            "--out",
            str(tmp_path),
            "--strict",
        ]
    )
    assert code == 1


def test_missing_file_reports_error(tmp_path: Path, capsys) -> None:
    code = main(["scan", str(tmp_path / "nope.csv"), "--out", str(tmp_path)])
    assert code == 2
    assert "payrecon:" in capsys.readouterr().err
