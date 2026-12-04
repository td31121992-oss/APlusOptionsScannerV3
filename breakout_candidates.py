"""Intraday breakout candidates (READ ONLY: information for the dashboard, nothing here allows, blocks or places a trade).

From the per-minute market watch (data/chart_history/<day>/market_watch_1m.csv) for every F&O stock:

    opening range   day high / low at 09:29 (first 15 minutes)
    breakout        the last price is beyond the opening range by at least BUFFER_PCT (above the high = bullish, below the low = bearish)
    fresh           the breakout started no more than MAX_AGE_MIN minutes ago (older ones are chases)
    not extended    the price is no more than MAX_EXT_PCT beyond the broken level (further = chasing)
    moving          average 5-minute range of the last hour (from the 1-minute prices) at least MIN_VOL60_PCT (quiet stocks lost money in our trade history, both halves)
    wide range      the opening range is at least MIN_OR_WIDTH_PCT wide (high over low)
    early           the breakout started before EARLY_BEFORE
    sector agrees   the stock's sector (median move from the previous close) points the same way

Volume is not in this file, so it is not part of the test. Each candidate gets a score = how many of the six tests (fresh, not extended, moving, wide range, early, sector) it passes; the list
shows all breakouts, best first, with the failed tests named. breakout_study.py checks on the saved days whether the tests tell winners from losers.
"""

from __future__ import annotations

import csv
import statistics as st
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
BUFFER_PCT = 0.10
MAX_AGE_MIN = 30
MAX_EXT_PCT = 1.0
MIN_OR_WIDTH_PCT = 1.2       # wide opening range: runners were 6% of breakouts from the narrowest quarter and 18% from the widest, in both halves of the days
EARLY_BEFORE = "10:00"       # the break started before this time: 15% runners before 10:00 against 5.5% after 10:30
MIN_VOL60_PCT = 0.40        # measured from the once-a-minute prices; the trade tag (true 5-minute candle ranges) reads 1.72x higher (corr 0.94), so this equals its 0.69%
OR_END = "09:29"
FIRST_SCAN = "09:30"


def _f(v: Any) -> float:
    try:
        x = float(v)
        return x if x == x else 0.0
    except (TypeError, ValueError):
        return 0.0


def _mins(hhmm: str) -> int:
    return int(hhmm[:2]) * 60 + int(hhmm[3:5])


def load_day(day: str, root: Path = ROOT) -> dict[str, dict[str, Any]]:
    """symbol -> {sector, rows: [(minute, ltp, day_high, day_low, from_prev_close_pct)]} in time order."""
    path = root / "data" / "chart_history" / day / "market_watch_1m.csv"
    out: dict[str, dict[str, Any]] = {}
    try:
        with path.open(encoding="utf-8-sig", newline="") as h:
            for r in csv.DictReader(h):
                ltp = _f(r.get("ltp"))
                if ltp <= 0:
                    continue
                d = out.setdefault(r["symbol"], {"sector": r.get("sector") or "", "rows": []})
                d["rows"].append((str(r["minute"])[:5], ltp, _f(r.get("day_high")), _f(r.get("day_low")), _f(r.get("from_prev_close_pct"))))
    except OSError:
        return {}
    return out


def vol60(rows: list[tuple], upto: str) -> float | None:
    """Average range (%) of the 5-minute windows in the hour up to `upto`, from the per-minute prices."""
    end = _mins(upto)
    pts = [(_mins(m), p) for m, p, *_ in rows if end - 60 < _mins(m) <= end]
    if len(pts) < 20:
        return None
    ranges = []
    for k in range(12):
        w = [p for t, p in pts if end - 60 + 5 * k < t <= end - 60 + 5 * (k + 1)]
        if len(w) >= 2:
            ranges.append((max(w) - min(w)) / (sum(w) / len(w)) * 100)
    return sum(ranges) / len(ranges) if len(ranges) >= 6 else None


def sector_moves(data: dict[str, dict[str, Any]], at: str) -> dict[str, float]:
    by: dict[str, list[float]] = {}
    for d in data.values():
        v = [r[4] for r in d["rows"] if r[0] <= at]
        if v and d["sector"]:
            by.setdefault(d["sector"], []).append(v[-1])
    return {s: st.median(v) for s, v in by.items() if len(v) >= 3}


def evaluate(sym: str, d: dict[str, Any], at: str, sectors: dict[str, float]) -> dict[str, Any] | None:
    rows = [r for r in d["rows"] if r[0] <= at]
    orows = [r for r in rows if r[0] <= OR_END]
    if not orows or at < FIRST_SCAN or not rows:
        return None
    last = rows[-1]
    if _mins(at) - _mins(last[0]) > 5:                    # stale: the stock has no recent price
        return None
    or_hi, or_lo = orows[-1][2], orows[-1][3]
    if or_hi <= 0 or or_lo <= 0 or or_hi <= or_lo:
        return None
    px = last[1]
    if px > or_hi * (1 + BUFFER_PCT / 100):
        side, level = "BULLISH", or_hi
        broken = [r for r in rows if r[0] > OR_END and r[1] > or_hi * (1 + BUFFER_PCT / 100)]
        ext = (px / level - 1) * 100
    elif px < or_lo * (1 - BUFFER_PCT / 100):
        side, level = "BEARISH", or_lo
        broken = [r for r in rows if r[0] > OR_END and r[1] < or_lo * (1 - BUFFER_PCT / 100)]
        ext = (level / px - 1) * 100
    else:
        return None
    first = broken[0][0] if broken else last[0]
    age = _mins(last[0]) - _mins(first)
    v = vol60(rows, last[0])
    sec = sectors.get(d["sector"])
    sec_ok = None if sec is None else (sec > 0.1 if side == "BULLISH" else sec < -0.1)
    or_w = (or_hi / or_lo - 1) * 100
    tests = {"fresh": age <= MAX_AGE_MIN, "not extended": ext <= MAX_EXT_PCT, "moving": v is not None and v >= MIN_VOL60_PCT, "wide range": or_w >= MIN_OR_WIDTH_PCT, "early": first < EARLY_BEFORE, "sector agrees": bool(sec_ok)}
    return {"symbol": sym, "side": side, "sector": d["sector"], "time": last[0], "price": px, "level": level, "or_high": or_hi, "or_low": or_lo, "or_width": round(or_w, 2), "ext_pct": round(ext, 2),
            "first_break": first, "age_min": age, "vol60": None if v is None else round(v, 2), "sector_move": None if sec is None else round(sec, 2),
            "from_prev_close": last[4], "tests": tests, "score": sum(tests.values()), "failed": [k for k, ok in tests.items() if not ok]}


def scan(day: str, at: str | None = None, root: Path = ROOT) -> list[dict[str, Any]]:
    data = load_day(day, root)
    if not data:
        return []
    at = at or max(r[0] for d in data.values() for r in d["rows"][-1:])
    sectors = sector_moves(data, at)
    out = [x for s, d in data.items() if (x := evaluate(s, d, at, sectors))]
    out.sort(key=lambda x: (-x["score"], x["age_min"], x["ext_pct"]))
    return out

_DAY: dict[tuple[str, str], tuple[dict[str, dict[str, Any]], dict[str, dict[str, float]]]] = {}


def trade_breakout(trade: dict[str, Any], root: Path = ROOT) -> bool | None:
    """For the G35 forward watch: True when, at the minute of entry, the stock was a FRESH, NOT EXTENDED opening-range breakout in the trade's direction; False when it was not (inside the range,
    already stale or extended, or the other way). None when the day has no saved prices for the stock."""
    day, at = str(trade.get("entry_time") or "")[:10], str(trade.get("entry_time") or "")[11:16]
    if not day or not at:
        return None
    key = (str(root), day)
    if key not in _DAY:
        _DAY[key] = (load_day(day, root), {})
    data, secs = _DAY[key]
    d = data.get(str(trade.get("symbol")))
    if not d:
        return None
    if at not in secs:
        secs[at] = sector_moves(data, at)
    x = evaluate(str(trade.get("symbol")), d, at, secs[at])
    if x is None:
        return False
    want = "BULLISH" if str(trade.get("option_type")) == "CE" else "BEARISH"
    return x["side"] == want and x["tests"]["fresh"] and x["tests"]["not extended"]


def main() -> int:
    import sys
    from datetime import date

    day = sys.argv[1] if len(sys.argv) > 1 else date.today().isoformat()
    at = sys.argv[2] if len(sys.argv) > 2 else None
    res = scan(day, at)
    print(f"{day} {at or 'latest'}: {len(res)} breakouts")
    for x in res[:25]:
        print(f"{x['symbol']:12s}{x['side'][:4]} score {x['score']}/6  broke {x['first_break']} ({x['age_min']}m ago)  {x['ext_pct']:+.2f}% past {x['level']:g}  vol60 {x['vol60']}  sector {x['sector_move']}  fails: {', '.join(x['failed']) or '-'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
