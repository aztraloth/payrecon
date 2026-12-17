"""Read amounts, dates and names from real-world exports.

Exports are messy: amounts arrive as ``1.234,56`` or ``$1,234.56``, dates as
``03/09/2026`` or ``2026-09-03``, and names with accents. These helpers turn
all of that into plain Python values.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime
from difflib import SequenceMatcher

_SPACES = re.compile(r"\s+")
_NOT_AMOUNT = re.compile(r"[^0-9,.\-]")


def parse_amount(value: object) -> float:
    """Read ``1.234,56``, ``$1,234.56`` or ``1234.5`` as a float."""
    if isinstance(value, bool):
        raise TypeError("not an amount")
    if isinstance(value, (int, float)):
        return float(value)

    text = str(value).strip()
    if not text or text in {"-", "--", "—"}:
        raise ValueError("empty amount")

    negative = text.startswith("(") or text.lstrip().startswith("-")
    cleaned = _NOT_AMOUNT.sub("", text).lstrip("-")

    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        cleaned = _one_separator(cleaned, ",")
    elif "." in cleaned:
        cleaned = _one_separator(cleaned, ".")

    if not cleaned or cleaned == "-":
        raise ValueError(f"not an amount: {value!r}")

    amount = float(cleaned)
    return -amount if negative else amount


def _one_separator(text: str, separator: str) -> str:
    """Decide whether the separator is decimal or thousands."""
    parts = text.split(separator)
    if len(parts) == 2 and 1 <= len(parts[1]) <= 2:
        return text.replace(separator, ".")
    if len(parts) > 2 and len(parts[-1]) <= 2:
        return "".join(parts[:-1]) + "." + parts[-1]
    return text.replace(separator, "")


def parse_date(value: object, day_first: bool = True) -> date | None:
    """Read the date part of a cell. Returns None when it is not a date."""
    text = str(value or "").strip()
    if not text:
        return None
    text = text.replace("T", " ").split(" ")[0]

    formats = ["%Y-%m-%d", "%Y/%m/%d"]
    if day_first:
        formats += ["%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y", "%m/%d/%Y"]
    else:
        formats += ["%m/%d/%Y", "%m-%d-%Y", "%m/%d/%y", "%d/%m/%Y"]

    for fmt in formats:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def fold(text: str | None) -> str:
    """Lowercase, remove accents and punctuation, collapse spaces."""
    if not text:
        return ""
    normalized = unicodedata.normalize("NFKD", str(text))
    plain = "".join(char for char in normalized if not unicodedata.combining(char))
    plain = re.sub(r"[^a-z0-9]+", " ", plain.lower())
    return _SPACES.sub(" ", plain).strip()


def similarity(left: str | None, right: str | None) -> float:
    """How alike two names are, from 0 to 1."""
    a, b = fold(left), fold(right)
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def normalize_ref(value: str | None) -> str:
    """Keep only letters and digits, so ``ORD-1001`` equals ``ord 1001``."""
    if not value:
        return ""
    return re.sub(r"[^a-z0-9]", "", str(value).lower())
