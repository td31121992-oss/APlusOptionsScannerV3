"""The two signal rules, fixed on 29 Dec 2026 exactly as they were tested (the confirmed rule lost 2.38% per option trade in that test).

EARLY      3-minute candle 09:24-14:30: volume >= 2x its time-slot average, moves >= 0.2% our way, near-month futures OI up >= 0.5% in 15 minutes,
           stock not more than 1% from its open our way, close on the right side of VWAP.
CONFIRMED  5-minute close 09:30-14:30 newly beyond yesterday's high / low or the 09:15-09:30 range: volume >= 1.5x its time-slot average, average stock and
           sector both our way since their opens, close on the right side of VWAP and within 1.5% of it, the other level not within 0.5% ahead.

First signal per stock and side per day. A signal is dated at the END of its candle.
"""

from __future__ import annotations

from typing import Mapping

import pandas as pd

OPEN, CLOSE = 9 * 60 + 15, 15 * 60 + 30
MIN_NORM_DAYS = 5
COLUMNS = ["detector", "sym", "side", "m", "price"]


def resample(bars: pd.DataFrame, width: int) -> pd.DataFrame:
    """1-minute bars (day, sym, m, o, h, l, c, v) -> `width`-minute bars with VWAP, the day's open and the move from it."""
    slot = ((bars.m - OPEN) // width).astype(int)
    out = bars.sort_values(["day", "sym", "m"]).groupby(["day", "sym", slot.rename("slot")], sort=True).agg(
        o=("o", "first"), h=("h", "max"), l=("l", "min"), c=("c", "last"), v=("v", "sum")).reset_index()
    out["m"] = OPEN + (out.slot + 1) * width                      # the minute the candle is complete
    keys = [out.day, out.sym]
    out["vwap"] = ((out.h + out.l + out.c) / 3 * out.v).groupby(keys).cumsum() / out.v.groupby(keys).cumsum()
    out["open"] = out.groupby(["day", "sym"]).o.transform("first")
    out["mv"] = (out.c / out.open - 1) * 100
    return out


def norms(earlier: pd.DataFrame) -> pd.Series:
    """Average candle volume per (sym, slot) over earlier days, only where there are enough of them."""
    g = earlier.groupby(["sym", "slot"]).v
    return g.mean()[g.count() >= MIN_NORM_DAYS]


def _with_norm(today: pd.DataFrame, norm: pd.Series) -> pd.DataFrame:
    return today.join(norm.rename("norm"), on=["sym", "slot"])


def context(found: pd.DataFrame, today: pd.DataFrame, history: pd.DataFrame, futures: pd.DataFrame,
            previous: Mapping[str, tuple[float, float]], sectors: Mapping[str, str]) -> list[dict[str, object]]:
    """What was known at each signal, recorded for later comparison only (no filter). `today` / `history` = 1-minute bars."""
    first_open = today.sort_values("m").groupby("sym").o.first()
    sector_of = {s: str(sectors.get(s, "?")) for s in first_open.index}
    days = max(history.day.nunique(), 1)
    out = []
    for c in found.itertuples():
        now = today[today.m < c.m]
        mine = now[now.sym == c.sym]
        move = (now.sort_values("m").groupby("sym").c.last() / first_open - 1).dropna() * 100
        same = move[[sector_of.get(s) == sector_of.get(c.sym) for s in move.index]]
        volume = mine.v.sum()
        usual = history[(history.sym == c.sym) & (history.m < c.m)].v.sum() / days
        vwap = ((mine.h + mine.l + mine.c) / 3 * mine.v).sum() / volume if volume else None
        f = futures[(futures.sym == c.sym) & (futures["min"] <= c.m)].sort_values("min")
        before = f[f["min"] <= c.m - 15]
        orb = mine[mine.m < OPEN + 15]
        pair = [x for x in (previous.get(c.sym, (None, None))[0 if c.side == 1 else 1], (orb.h.max() if c.side == 1 else orb.l.min()) if len(orb) else None) if x]
        passed = [x for x in pair if c.side * (c.price - x) > 0]
        out.append({"level": round((max if c.side == 1 else min)(passed), 2) if passed else "",
                    "vwap_pct": round((c.price / vwap - 1) * 100, 2) if vwap else "",
                    "rel_volume": round(volume / usual, 2) if usual else "",
                    "oi_chg_pct": round((f.oi.iloc[-1] / before.oi.iloc[-1] - 1) * 100, 2) if len(before) else "",
                    "sector_pct": round(float(same.mean()), 2) if len(same) else "",
                    "market_pct": round(float(move.mean()), 2) if len(move) else ""})
    return out


def early(today: pd.DataFrame, norm: pd.Series, futures: pd.DataFrame) -> pd.DataFrame:
    """`today` = 3-minute bars of one day; `futures` = sym, min, oi of the near-month future."""
    b = _with_norm(today, norm)
    f = futures.sort_values("min")

    def oi_at(back: int) -> pd.Series:
        q = pd.DataFrame({"sym": b.sym, "min": (b.m - back).astype(int), "i": b.index}).sort_values("min")
        return pd.merge_asof(q, f, on="min", by="sym", direction="backward", tolerance=4).set_index("i").oi.sort_index()

    b["oichg"] = (oi_at(1) / oi_at(16) - 1) * 100     # only readings a full minute old, so none can be from after the candle
    out = []
    for side in (1, -1):
        hit = b[(b.m >= 564) & (b.m <= 870) & (b.v >= 2 * b.norm) & (side * (b.c / b.o - 1) >= .002) & (b.oichg >= .5)
                & (side * b.mv <= 1.0) & (side * (b.c - b.vwap) > 0)]
        hit = hit.sort_values("m").drop_duplicates("sym")
        out.append(pd.DataFrame({"detector": "EARLY", "sym": hit.sym, "side": side, "m": hit.m, "price": hit.c}))
    return pd.concat(out, ignore_index=True)[COLUMNS]


def confirmed(today: pd.DataFrame, norm: pd.Series, previous: Mapping[str, tuple[float, float]], sectors: Mapping[str, str]) -> pd.DataFrame:
    """`today` = 5-minute bars of one day; `previous` = sym -> (yesterday's high, yesterday's low)."""
    b = _with_norm(today, norm)
    b["sec"] = b.sym.map(lambda s: str(sectors.get(s, "?")))
    b["mkt"] = b.groupby("m").mv.transform("mean")
    b["secmv"] = b.groupby(["m", "sec"]).mv.transform("mean")
    rows = []
    for sym, d in b.groupby("sym", sort=False):
        d = d.sort_values("m").reset_index(drop=True)
        orb = d[d.m <= OPEN + 15]
        if sym not in previous or orb.empty:
            continue
        levels = {1: (previous[sym][0], orb.h.max()), -1: (previous[sym][1], orb.l.min())}
        done: set[int] = set()
        for i in range(3, len(d)):
            r = d.iloc[i]
            if not OPEN + 20 <= r.m <= 875 or not r.norm > 0 or r.v < 1.5 * r.norm:
                continue
            for side, pair in levels.items():
                fresh = any(side * (r.c - x) > 0 and side * (d.c[i - 1] - x) <= 0 for x in pair)
                if side in done or not fresh or side * r.mkt <= 0 or side * r.secmv <= 0 or side * (r.c - r.vwap) <= 0 or abs(r.c / r.vwap - 1) > .015:
                    continue
                if any(0 < side * (x - r.c) / r.c < .005 for x in pair):
                    continue
                done.add(side)
                rows.append(("CONFIRMED", sym, side, int(r.m), float(r.c)))
    return pd.DataFrame(rows, columns=COLUMNS)
