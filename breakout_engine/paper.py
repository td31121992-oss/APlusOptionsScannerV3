"""After the close: find the day's candidates in the recorded data, price them on option candles and write them down. Paper only.

    python -m breakout_engine.paper [--day YYYY-MM-DD]

Option rule (as tested): at-the-money, buy only after the price rises 3% within 15 minutes of the signal, -16% stop, the usual stop steps, sold at the close,
1% cost. Option candles are fetched from Upstox at low priority; nothing else is requested.
"""

from __future__ import annotations

import argparse
import sys
import time as clock
from datetime import date, datetime, time
from pathlib import Path
from typing import Any, Sequence

import pandas as pd

from breakout_engine import detectors, records
from giveback_shadow import steps

ROOT = records.ROOT
HISTORY_DAYS = 10                          # earlier sessions used for the usual volume of each time of day
STOP, FOLLOW, COST = -16.0, 1.03, 1.0


def minute_bars(day: str, root: Path = ROOT) -> pd.DataFrame:
    """1-minute bars of every stock from the recorded ticks, kept in data/breakout_engine/bars so a day is read only once."""
    cache = root / "data" / "breakout_engine" / "bars" / f"{day}.csv.gz"
    if cache.exists():
        return pd.read_csv(cache)
    out = []
    for path in sorted((root / "data" / "ticks" / day).glob("*.csv.gz")):
        try:
            t = pd.read_csv(path, usecols=["ts", "ltp", "vol"])
        except Exception:                  # noqa: BLE001 - one damaged file must not stop the run
            continue
        m = t.ts.str[:2].astype(int) * 60 + t.ts.str[3:5].astype(int)
        keep = (m >= detectors.OPEN) & (m < detectors.CLOSE) & (t.ltp > 0)
        t, m = t[keep], m[keep]
        if t.empty:
            continue
        a = t.groupby(m.rename("m")).agg(o=("ltp", "first"), h=("ltp", "max"), l=("ltp", "min"), c=("ltp", "last"), total=("vol", "last")).reset_index()
        a["v"] = a.total.diff().fillna(a.total).clip(lower=0)
        a["day"], a["sym"] = day, path.name[:-7]
        out.append(a.drop(columns="total"))
    bars = pd.concat(out, ignore_index=True) if out else pd.DataFrame(columns=["m", "o", "h", "l", "c", "v", "day", "sym"])
    if out and day < date.today().isoformat() or out and datetime.now().time() >= time(15, 30):
        cache.parent.mkdir(parents=True, exist_ok=True)
        bars.to_csv(cache, index=False)
    return bars


def futures_oi(day: str, root: Path = ROOT) -> pd.DataFrame:
    f = pd.read_csv(root / "data" / "futures" / f"{day}.csv.gz", usecols=["captured_at", "symbol", "contract", "oi"], on_bad_lines="skip")
    f = f[(f.contract == "NEAR") & (f.oi > 0)]
    f["min"] = f.captured_at.str[11:13].astype(int) * 60 + f.captured_at.str[14:16].astype(int)
    return f.rename(columns={"symbol": "sym"})[["sym", "min", "oi"]]


def candidates(day: str, root: Path = ROOT) -> pd.DataFrame:
    days = sorted(p.name for p in (root / "data" / "ticks").iterdir() if p.is_dir() and p.name <= day)
    if not days or days[-1] != day:
        raise RuntimeError(f"no recorded ticks for {day}")
    earlier = [minute_bars(d, root) for d in days[-HISTORY_DAYS - 1:-1]]
    if len(earlier) < detectors.MIN_NORM_DAYS:
        raise RuntimeError("fewer than 5 earlier days of ticks")
    today, history = minute_bars(day, root), pd.concat(earlier, ignore_index=True)
    import derived_tags
    last = earlier[-1].groupby("sym").agg(h=("h", "max"), l=("l", "min"))
    futures, sectors = futures_oi(day, root), derived_tags.sector_labels(root)
    previous = {s: (r.h, r.l) for s, r in last.iterrows()}
    early = detectors.early(detectors.resample(today, 3), detectors.norms(detectors.resample(history, 3)), futures)
    conf = detectors.confirmed(detectors.resample(today, 5), detectors.norms(detectors.resample(history, 5)),
                               previous, sectors)
    found = pd.concat([early, conf], ignore_index=True).sort_values(["m", "sym"]).reset_index(drop=True)
    return found.join(pd.DataFrame(detectors.context(found, today, history, futures, previous, sectors)))


def price_trade(rows: Sequence[Sequence[float]], signal_minute: int) -> tuple[str, float | None, float | None]:
    """rows = (minute, open, high, low, close) 5-minute option candles. -> (status, entry, result % of premium after cost)."""
    after = [r for r in rows if signal_minute <= r[0] <= 15 * 60 + 25]
    if not after or not after[0][1] > 0:
        return "NO_OPTION_PRICE", None, None
    trigger = after[0][1] * FOLLOW
    hit = next((i for i, r in enumerate(after[:3]) if r[2] >= trigger), None)
    if hit is None:
        return "NO_FOLLOW_THROUGH", None, None
    entry, rest = max(trigger, after[hit][1]), after[hit + 1:]
    if (after[hit][3] / entry - 1) * 100 <= STOP:          # the order inside the entry candle is unknown: count it as stopped
        return "TRADED", entry, STOP - COST
    stop, peak = STOP, 0.0
    for _, o, h, low, _c in rest:
        if (low / entry - 1) * 100 <= stop:
            return "TRADED", entry, min(stop, (o / entry - 1) * 100) - COST
        peak = max(peak, (h / entry - 1) * 100)
        level = steps(peak)
        if level is not None:
            stop = max(stop, level)
    return "TRADED", entry, ((rest[-1][4] / entry - 1) * 100 if rest else 0.0) - COST


def patient(call, tries: int = 60, pause: float = 60.0, sleep=clock.sleep):
    """Run an Upstox call; while the shared request budget is used up (the scanner and recorders come first), wait and try again."""
    for attempt in range(tries):
        try:
            return call()
        except Exception as error:                                                        # noqa: BLE001
            if "budget" not in str(error) or attempt == tries - 1:
                raise
            sleep(pause)


def run(day: str, root: Path = ROOT) -> list[dict[str, Any]]:
    from dotenv import load_dotenv
    load_dotenv(root / ".env")
    from core.upstox_client import UpstoxClient, priority_scope
    from order_book_recorder import _universe

    found, universe = candidates(day, root), _universe()
    client, chains, out = UpstoxClient(), {}, []
    wanted = date.fromisoformat(day)
    with priority_scope("low"):
        for c in found.itertuples():
            side = "CE" if c.side == 1 else "PE"
            row = {"day": day, "detector": c.detector, "symbol": c.sym, "side": side, "signal_time": f"{c.m // 60:02d}:{c.m % 60:02d}",
                   "price": round(c.price, 2), "strike": "", "status": "NO_OPTION_PRICE", "entry": "", "result_pct": "", "stop": "",
                   "level": c.level, "vwap_pct": c.vwap_pct, "rel_volume": c.rel_volume, "oi_chg_pct": c.oi_chg_pct, "sector_pct": c.sector_pct, "market_pct": c.market_pct}
            out.append(row)
            try:
                sid = universe[c.sym]
                if c.sym not in chains:                                                   # the first expiry after the signal day
                    expiry = next(e for e in patient(lambda: client.get_expiries(sid)) if e > day)
                    chains[c.sym] = patient(lambda: client.get_option_chain(sid, expiry))
                legs = [(r["strike"], r[side.lower()]) for r in chains[c.sym]["rows"] if r.get(side.lower())]
                strike, leg = min(legs, key=lambda x: abs(x[0] - c.price))
                if abs(strike / c.price - 1) > 0.025:
                    continue
                k = patient(lambda: client.get_intraday_candles(security_id=leg["security_id"], segment="NSE_FNO", interval=5,
                                                from_datetime=datetime.combine(wanted, time(9, 15)).astimezone(),
                                                to_datetime=datetime.combine(wanted, time(15, 30)).astimezone()))
                bars = []
                for ts, o, h, low, close in zip(k["timestamp"], k["open"], k["high"], k["low"], k["close"]):
                    at = datetime.fromtimestamp(ts).astimezone()
                    if at.date() == wanted:
                        bars.append((at.hour * 60 + at.minute, o, h, low, close))
                status, entry, result = price_trade(bars, c.m)
                row.update(strike=strike, status=status, stop="" if entry is None else round(entry * (1 + STOP / 100), 2), entry="" if entry is None else round(entry, 2), result_pct="" if result is None else round(result, 2))
            except Exception as error:                                                    # noqa: BLE001
                row["status"] = "ERROR"                                                   # not the same as "there was no price"
                print(f"{c.sym} {side}: {error}", file=sys.stderr)
    records.save(day, out)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--day", default=date.today().isoformat())
    day = parser.parse_args().day
    from trading_calendar import is_trading_day
    if not is_trading_day(date.fromisoformat(day)):
        print(f"{day} is not a trading day")
        return 0
    if day == date.today().isoformat() and datetime.now().time() < time(15, 30):
        print("run after 15:30, when the day is complete")
        return 1
    rows = run(day)
    for name, s in records.summary(rows).items():
        print(f"{name}: {s['candidates']} candidates, {s['trades']} traded, average {s['average']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
