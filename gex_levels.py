"""GEX levels per stock and day (RESEARCH / INFORMATION ONLY: nothing here allows, blocks or exits a trade).

From the chain collector's FIRST capture of the day (09:14, open interest settled overnight, so the levels are fixed before the open - walls do not move intraday) it works out, per stock:

    call wall    the strike at or above the spot with the most call open interest        put wall    the strike at or below the spot with the most put open interest
    gamma regime sign of net dealer gamma at the spot  (+ = positive gamma: dealers long calls, short puts, the usual textbook assumption; - = negative)
    flip level   the price where net gamma crosses zero, nearest the spot (None when it does not cross inside +-10%)
    atm_iv       a flat volatility from the ATM straddle (the pre-open capture carries no Greeks), used only to size gamma

Gamma per strike is Black-Scholes gamma (r = 0) from that flat volatility; GEX per strike = +/- gamma x open interest x spot^2 x 1% (calls +, puts -). Only the strikes the collector keeps
(about +-8 around the money, nearest expiry) are in the sum, so a wall on the outermost strike is flagged `edge` (it may really lie further out). This is a MODEL: the dealer assumption is
unproven for Indian single-stock options, which is why gex_study.py tests it on the saved history before anything is read into it.

    python gex_levels.py [YYYY-MM-DD]      print the levels for a day (default: the latest with data)
"""

from __future__ import annotations

import csv
import gzip
import math
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
_CACHE: dict[tuple[str, str], dict[str, dict[str, Any]]] = {}


def _f(v: Any) -> float:
    try:
        x = float(v)
        return x if x == x else 0.0
    except (TypeError, ValueError):
        return 0.0


def gamma(s: float, k: float, sigma: float, t: float) -> float:
    if s <= 0 or k <= 0 or sigma <= 0 or t <= 0:
        return 0.0
    v = sigma * math.sqrt(t)
    d1 = (math.log(s / k) + 0.5 * sigma * sigma * t) / v
    return math.exp(-0.5 * d1 * d1) / math.sqrt(2 * math.pi) / (s * v)


def net_gex(s: float, legs: list[tuple[float, str, float]], sigma: float, t: float) -> float:
    return sum((1.0 if side == "CE" else -1.0) * gamma(s, k, sigma, t) * oi for k, side, oi in legs) * s * s * 0.01


def stock_levels(day: date, rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    """rows = the legs of one stock from the first capture. None when the chain is too thin to say anything."""
    if not rows:
        return None
    spot = _f(rows[0].get("spot"))
    exp = min((r.get("expiry") for r in rows if r.get("expiry")), default=None)
    if spot <= 0 or not exp:
        return None
    try:
        t = max((date.fromisoformat(str(exp)[:10]) - day).days, 0.5) / 365.0
    except ValueError:
        return None
    legs = [(_f(r["strike"]), r["side"], _f(r["oi"])) for r in rows if r.get("expiry") == exp and _f(r.get("oi")) > 0]
    strikes = sorted({k for k, _, _ in legs})
    if len(strikes) < 5:
        return None
    ltp = {(_f(r["strike"]), r["side"]): _f(r.get("ltp")) for r in rows if r.get("expiry") == exp}
    atm = min(strikes, key=lambda k: abs(k - spot))
    straddle = ltp.get((atm, "CE"), 0.0) + ltp.get((atm, "PE"), 0.0)
    sigma = min(max(straddle / (0.8 * spot * math.sqrt(t)), 0.10), 2.0) if straddle > 0 else 0.35
    ce = {k: oi for k, side, oi in legs if side == "CE"}
    pe = {k: oi for k, side, oi in legs if side == "PE"}
    up = {k: v for k, v in ce.items() if k >= spot}
    dn = {k: v for k, v in pe.items() if k <= spot}
    if not up or not dn:
        return None
    cw, pw = max(up, key=up.get), max(dn, key=dn.get)
    g0 = net_gex(spot, legs, sigma, t)
    flip = None
    prev_s, prev_g = None, None
    best = None
    for i in range(-40, 41):
        s = spot * (1 + i * 0.0025)
        g = net_gex(s, legs, sigma, t)
        if prev_g is not None and (prev_g < 0) != (g < 0) and prev_g != g:
            x = prev_s + (s - prev_s) * (-prev_g) / (g - prev_g)
            if best is None or abs(x - spot) < abs(best - spot):
                best = x
        prev_s, prev_g = s, g
    flip = best
    return {"spot": spot, "expiry": str(exp)[:10], "call_wall": cw, "put_wall": pw, "call_wall_edge": cw == strikes[-1], "put_wall_edge": pw == strikes[0], "regime": 1 if g0 > 0 else -1,
            "net_gex": g0, "flip": flip, "atm_iv": sigma, "t_years": t, "strikes": strikes, "ce_oi": ce, "pe_oi": pe, "n_strikes": len(strikes)}


def strike_table(lv: dict[str, Any]) -> dict[str, Any]:
    """Per strike: call GEX, put GEX (negative), net, open interest, distance from the spot - in Rs crore per 1% move of the stock - and the totals. Information only."""
    spot, sigma, t = lv["spot"], lv["atm_iv"], lv["t_years"]
    rows = []
    for k in lv["strikes"]:
        g = gamma(spot, k, sigma, t) * spot * spot * 0.01 / 1e7
        c, p = g * lv["ce_oi"].get(k, 0.0), -g * lv["pe_oi"].get(k, 0.0)
        rows.append({"strike": k, "call_gex": round(c, 4), "put_gex": round(p, 4), "net_gex": round(c + p, 4), "ce_oi": lv["ce_oi"].get(k, 0.0), "pe_oi": lv["pe_oi"].get(k, 0.0), "dist_pct": round((k / spot - 1) * 100, 2)})
    cg, pg = sum(r["call_gex"] for r in rows), sum(r["put_gex"] for r in rows)
    return {"rows": rows, "call_gex": round(cg, 3), "put_gex": round(pg, 3), "net_gex": round(cg + pg, 3), "total_gex": round(cg - pg, 3), "ratio": round(cg / -pg, 2) if pg < 0 else None,
            "call_wall_dist": round((lv["call_wall"] / spot - 1) * 100, 2), "put_wall_dist": round((lv["put_wall"] / spot - 1) * 100, 2), "spot": spot}


def first_capture(day: str, root: Path = ROOT) -> dict[str, list[dict[str, Any]]]:
    path = root / "data" / "options_intelligence_upstox" / day / "option_chain_rows.csv.gz"
    out: dict[str, list[dict[str, Any]]] = {}
    first = ""
    try:
        with gzip.open(path, "rt", encoding="utf-8", newline="") as h:
            for r in csv.DictReader(h):
                stamp = r["captured_at"]
                if not first:
                    first = stamp
                if stamp[:16] > first[:16]:
                    break
                out.setdefault(r["symbol"], []).append(r)
    except (OSError, EOFError):
        return {}
    return out


def levels(day: str, root: Path = ROOT) -> dict[str, dict[str, Any]]:
    key = (str(root), day)
    if key not in _CACHE:
        d = date.fromisoformat(day)
        _CACHE[key] = {sym: lv for sym, rows in first_capture(day, root).items() if (lv := stock_levels(d, rows))}
    return _CACHE[key]


def into_wall(trade: dict[str, Any], pct: float = 0.5, root: Path = ROOT) -> bool | None:
    """True when the trade enters within `pct` % of the wall that opposes it (a call just below the call wall, a put just above the put wall). None: no levels for that stock and day."""
    day = str(trade.get("entry_time") or "")[:10]
    lv = levels(day, root).get(str(trade.get("symbol"))) if day else None
    s = _f(trade.get("underlying_entry")) or (lv or {}).get("spot", 0.0)
    if not lv or s <= 0:
        return None
    if str(trade.get("option_type")) == "CE":
        return 0 <= (lv["call_wall"] - s) / s * 100 <= pct
    return 0 <= (s - lv["put_wall"]) / s * 100 <= pct


def main() -> int:
    base = ROOT / "data" / "options_intelligence_upstox"
    days = sorted(p.name for p in base.iterdir() if (p / "option_chain_rows.csv.gz").exists())
    day = sys.argv[1] if len(sys.argv) > 1 else days[-1]
    lv = levels(day)
    print(f"GEX levels for {day}: {len(lv)} stocks (first capture of the day)")
    for sym, x in sorted(lv.items())[:40]:
        print(f"{sym:12s} spot {x['spot']:9.2f}  put wall {x['put_wall']:g}{'*' if x['put_wall_edge'] else ' '}  call wall {x['call_wall']:g}{'*' if x['call_wall_edge'] else ' '}  flip {('%.1f' % x['flip']) if x['flip'] else '-':>9}  "
              f"{'POSITIVE' if x['regime'] > 0 else 'NEGATIVE'} gamma  iv~{x['atm_iv'] * 100:.0f}%")
    print("* = wall on the outermost kept strike (may lie further out)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
