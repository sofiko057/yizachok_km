"""EUR conversion with ECB reference rates.

Tries the public ECB Data API first; if it is unreachable, uses the synthetic
fallback table in config/ecb_fallback.json and says so in the result.
"""
from __future__ import annotations

import csv
import io
import json
import urllib.request
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

FALLBACK = json.loads((Path(__file__).parent / "config" / "ecb_fallback.json").read_text())
ECB_URL = "https://data-api.ecb.europa.eu/service/data/EXR/D.{cur}.EUR.SP00.A?startPeriod={start}&endPeriod={end}&format=csvdata"


@lru_cache(maxsize=256)
def _ecb_series(cur: str, start: str, end: str) -> dict[str, float]:
    url = ECB_URL.format(cur=cur, start=start, end=end)
    with urllib.request.urlopen(url, timeout=4) as r:
        text = r.read().decode()
    rows = csv.DictReader(io.StringIO(text))
    return {row["TIME_PERIOD"]: float(row["OBS_VALUE"]) for row in rows if row.get("OBS_VALUE")}


def rate_for(cur: str, day: str) -> tuple[float, str, str]:
    """Return (units per EUR, rate date used, source label)."""
    cur = cur.upper()
    if cur == "EUR":
        return 1.0, day, "EUR"
    d = date.fromisoformat(day)
    start = (d - timedelta(days=7)).isoformat()
    try:
        series = _ecb_series(cur, start, day)
        # ECB publishes on working days only -> take the latest rate on/before the day
        for k in sorted(series, reverse=True):
            if k <= day:
                return series[k], k, "ECB reference rate (live)"
    except Exception:
        pass
    table = FALLBACK.get(cur)
    if not table:
        raise ValueError(f"No exchange rate for {cur}")
    if day in table:
        return table[day], day, "SYNTHETIC fallback rate (ECB offline)"
    return table["default"], day, "SYNTHETIC fallback rate (ECB offline)"


def to_eur(amount: float, cur: str, day: str) -> dict:
    rate, rate_date, source = rate_for(cur, day)
    return {"eur": round(amount / rate, 2), "rate": rate, "rate_date": rate_date, "source": source}
