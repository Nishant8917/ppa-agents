"""Units: detection from header text, and conversion between them (deterministic)."""
from __future__ import annotations

import re

# Value of 1 unit in rupees (or dollars for USD units).
FACTORS = {
    "INR": 1.0, "INR_thousand": 1e3, "INR_lakh": 1e5, "INR_mn": 1e6, "INR_crore": 1e7,
    "USD": 1.0, "USD_thousand": 1e3, "USD_mn": 1e6,
}
LABELS = {
    "INR": "₹", "INR_thousand": "₹ thousand", "INR_lakh": "₹ lakh", "INR_mn": "₹ million",
    "INR_crore": "₹ crore", "USD": "USD", "USD_thousand": "USD thousand", "USD_mn": "USD million",
}

_PATTERNS: list[tuple[str, str]] = [
    (r"\b(?:usd|us\$|\$)\s*(?:in\s+)?(?:mn|million|millions|m)\b|\bin\s+usd\s+millions?\b", "USD_mn"),
    (r"\b(?:usd|us\$|\$)\s*(?:in\s+)?(?:'?000s?|thousands?)\b", "USD_thousand"),
    (r"\blakhs?\b|\blacs?\b|\blakh\b", "INR_lakh"),
    (r"\bcrores?\b|\bcr\.?(?=\s|$|\))", "INR_crore"),
    (r"\b(?:mn|million|millions)\b", "INR_mn"),
    (r"(?<![\d,.])'?000s?'?(?![\d,.])|\bthousands?\b", "INR_thousand"),
    (r"\b(?:in\s+)?(?:rupees|inr|rs\.?|₹)\s*(?:only)?\s*$|\bamount in (?:rs|inr|₹)\b(?!.*(?:lakh|crore|mn|million|000))", "INR"),
]


def _is_number(t: str) -> bool:
    try:
        float(t.replace(",", "").strip("() "))
        return True
    except ValueError:
        return False


def detect_unit(texts: list[str]) -> str | None:
    """Return a unit code from header/caption text, or None if no hint is present."""
    for t in texts:
        if not t or _is_number(t):
            continue
        low = t.lower()
        if not re.search(r"lakh|lac|crore|\bcr\b|cr\.|mn|million|000|thousand|rupee|inr|rs\.?|₹|usd|\$", low):
            continue
        for pattern, unit in _PATTERNS:
            if re.search(pattern, low):
                return unit
    return None


def convert(value: float, from_unit: str, to_unit: str) -> float:
    if from_unit == to_unit:
        return value
    if from_unit.split("_")[0] != to_unit.split("_")[0]:
        raise ValueError(f"cannot convert {from_unit} to {to_unit} without an FX rate")
    return value * FACTORS[from_unit] / FACTORS[to_unit]


_CUR = r"(INR|Rs\.?|₹|Rupees|USD|US\$|\$)"
_SCALE = {"crore": 1e7, "crores": 1e7, "cr": 1e7, "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5,
          "million": 1e6, "mn": 1e6, "m": 1e6, "billion": 1e9, "bn": 1e9, "thousand": 1e3, "k": 1e3}
_AMOUNT = re.compile(_CUR + r"\s*([\d,]+(?:\.\d+)?)\s*(crores?|cr|lakhs?|lacs?|million|mn|m|billion|bn|thousand|k)?\b",
                     re.I)


def parse_amount(text: str | None) -> tuple[float, str] | None:
    """'INR 1,250,000,000' -> (1250000000.0, 'INR'); '₹125 crore' -> (1250000000.0, 'INR').
    Deterministic parsing of an amount the model copied verbatim; returns absolute units."""
    if not text:
        return None
    m = _AMOUNT.search(text)
    if not m:
        return None
    cur = "USD" if m.group(1).upper().replace(".", "") in ("USD", "US$", "$") else "INR"
    n = float(m.group(2).replace(",", ""))
    scale = _SCALE.get((m.group(3) or "").lower(), 1.0)
    return n * scale, cur
