"""Shadow tag "futures gap moving against the trade" (records only; no trade is changed).

The futures gap is the near stock future's premium over the stock (basis_pct in data/futures/<day>.csv.gz). Its change over the 10 minutes up to the minute
before entry is signed by the trade's side (CE +, PE -). dx_basis_against is True when that signed change is at or below THRESHOLD, None without readings.
Registered 28 Dec 2026, judged on trades from 29 Dec. Before registration: the weakest third averaged -Rs 918 and 26% winners against -Rs 144 and 34% for the rest. In the first
test (weakest against strongest third, 934 trades) it held in both halves. It was one of 8 signals tried on past data.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parent
LOOKBACK_MINUTES, STALE_MINUTES = 10, 3
THRESHOLD = -0.036         # percentage points of basis


@lru_cache(maxsize=60)
def _day(root: str, day: str) -> dict[str, dict[int, float]]:
    """symbol -> {minute of day: basis %} for the near stock future; empty when the file is missing or damaged."""
    path = Path(root) / "data" / "futures" / f"{day}.csv.gz"
    if not path.exists():
        return {}
    import pandas as pd

    try:
        rows = pd.read_csv(path, usecols=["captured_at", "symbol", "contract", "basis_pct"], on_bad_lines="skip")
    except (OSError, EOFError, ValueError):
        return {}
    rows = rows[rows.contract == "NEAR"].dropna()
    out: dict[str, dict[int, float]] = {}
    for stamp, symbol, basis in zip(rows.captured_at.astype(str), rows.symbol, pd.to_numeric(rows.basis_pct, errors="coerce")):
        if basis == basis:
            out.setdefault(symbol, {})[int(stamp[11:13]) * 60 + int(stamp[14:16])] = float(basis)
    return out


def _at(series: Mapping[int, float], minute: int) -> float | None:
    for back in range(STALE_MINUTES + 1):
        if minute - back in series:
            return series[minute - back]
    return None


def signed_change(trade: Mapping[str, Any], root: Path = ROOT) -> float | None:
    try:
        entry = datetime.fromisoformat(str(trade.get("entry_time")))
    except ValueError:
        return None
    before = entry - timedelta(minutes=1)          # the last full minute known at entry
    minute = before.hour * 60 + before.minute
    series = _day(str(root), before.date().isoformat()).get(str(trade.get("symbol") or ""))
    if not series:
        return None
    now, earlier = _at(series, minute), _at(series, minute - LOOKBACK_MINUTES)
    if now is None or earlier is None:
        return None
    return (now - earlier) * (1 if trade.get("option_type") == "CE" else -1)


def tags(trade: Mapping[str, Any], root: Path = ROOT) -> dict[str, Any]:
    change = signed_change(trade, root)
    if change is None:
        return {"dx_basis_chg10": None, "dx_basis_against": None}
    return {"dx_basis_chg10": round(change, 4), "dx_basis_against": change <= THRESHOLD}
