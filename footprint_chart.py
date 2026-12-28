"""Footprint chart page (/footprint): traded quantity at each price, split into sellers x buyers, for each 5-minute candle. Read-only.

Built from data/ticks/<day>/<SYMBOL>.csv.gz (tick_recorder.py). ESTIMATE: one feed update can cover many trades, and its whole quantity is put at that
update's price on the side the recorder inferred.

Features per candle: delta, cumulative delta, volume, POC (busiest price), diagonal imbalances (3 to 1 against the price one step away), stacked
imbalances (3 or more in a row), absorption (one side hit hard but the candle closed the other way) and delta divergence (new day high or low in price
that cumulative delta did not confirm). None of these has been shown to predict anything on this data.
"""

from __future__ import annotations

import csv
import gzip
import html
import math
import re
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

ROOT = Path(__file__).resolve().parent
BAR_MINUTES = 5
RATIO, STACK, ABSORB = 3.0, 3, 0.25
SHOW_BARS = 14


def read_ticks(path: Path) -> list[tuple[str, float, float, str]]:
    """(HH:MM, price, quantity, side) for every update that traded. A file still being written is read as far as it goes."""
    out: list[tuple[str, float, float, str]] = []
    try:
        with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                try:
                    qty, price = float(row["tq"] or 0), float(row["ltp"])
                except (ValueError, KeyError, TypeError):
                    continue
                minute = str(row["ts"])[-12:][:5] if "T" not in str(row["ts"]) else str(row["ts"])[11:16]
                if qty > 0 and price > 0 and row.get("side") in ("B", "S") and "09:15" <= minute < "15:30":
                    out.append((minute, price, qty, row["side"]))
    except (OSError, EOFError):
        pass
    return out


def bar_of(minute: str) -> str:
    total = int(minute[:2]) * 60 + int(minute[3:])
    total -= (total - 555) % BAR_MINUTES
    return f"{total // 60:02d}:{total % 60:02d}"


def price_step(ticks: Sequence[tuple[str, float, float, str]], rows_per_bar: int = 10) -> float:
    """A round price bucket giving about `rows_per_bar` levels in a typical candle."""
    ranges: dict[str, list[float]] = {}
    for minute, price, _, _ in ticks:
        low_high = ranges.setdefault(bar_of(minute), [price, price])
        low_high[0], low_high[1] = min(low_high[0], price), max(low_high[1], price)
    typical = sorted(h - l for l, h in ranges.values())[len(ranges) // 2] if ranges else 0.0
    raw = max(typical / rows_per_bar, 0.05)
    size = 10 ** math.floor(math.log10(raw))
    return max(0.05, round(min((m * size for m in (1, 2, 5, 10)), key=lambda v: abs(v - raw)), 2))


def _imbalances(levels: Mapping[int, list[float]], minimum: float) -> tuple[set[int], set[int]]:
    """Diagonal comparison: buyers at a price against sellers one step below; sellers at a price against buyers one step above."""
    buy = {k for k, (_, b) in levels.items() if b >= minimum and b >= RATIO * max(levels.get(k - 1, [0, 0])[0], 1)}
    sell = {k for k, (s, _) in levels.items() if s >= minimum and s >= RATIO * max(levels.get(k + 1, [0, 0])[1], 1)}
    return buy, sell


def _longest_run(keys: Iterable[int]) -> int:
    best = run = 0
    previous = None
    for key in sorted(keys):
        run = run + 1 if previous is not None and key == previous + 1 else 1
        best, previous = max(best, run), key
    return best


def build(ticks: Sequence[tuple[str, float, float, str]], step: float) -> list[dict[str, Any]]:
    bars: list[dict[str, Any]] = []
    for minute, price, qty, side in ticks:
        start = bar_of(minute)
        if not bars or bars[-1]["time"] != start:
            bars.append({"time": start, "open": price, "high": price, "low": price, "close": price, "levels": {}, "run": 0.0, "min_delta": 0.0, "max_delta": 0.0})
        bar = bars[-1]
        bar["high"], bar["low"], bar["close"] = max(bar["high"], price), min(bar["low"], price), price
        cell = bar["levels"].setdefault(int(math.floor(price / step + 1e-6)), [0.0, 0.0])
        cell[1 if side == "B" else 0] += qty
        bar["run"] += qty if side == "B" else -qty            # delta as it built up inside the candle
        bar["min_delta"], bar["max_delta"] = min(bar["min_delta"], bar["run"]), max(bar["max_delta"], bar["run"])
    cumulative, day_high, day_low, delta_high, delta_low = 0.0, None, None, 0.0, 0.0
    for bar in bars:
        levels = bar["levels"]
        sold, bought = sum(v[0] for v in levels.values()), sum(v[1] for v in levels.values())
        volume, delta = sold + bought, bought - sold
        cumulative += delta
        buy, sell = _imbalances(levels, volume / max(len(levels), 1) * 0.5)
        flags = []
        if _longest_run(buy) >= STACK:
            flags.append("stacked buying")
        if _longest_run(sell) >= STACK:
            flags.append("stacked selling")
        if volume and delta / volume >= ABSORB and bar["close"] < bar["open"]:
            flags.append("buying absorbed")
        if volume and delta / volume <= -ABSORB and bar["close"] > bar["open"]:
            flags.append("selling absorbed")
        if day_high is not None and bar["high"] > day_high and cumulative < delta_high:
            flags.append("new high, weaker delta")
        if day_low is not None and bar["low"] < day_low and cumulative > delta_low:
            flags.append("new low, weaker selling")
        day_high = bar["high"] if day_high is None else max(day_high, bar["high"])
        day_low = bar["low"] if day_low is None else min(day_low, bar["low"])
        delta_high, delta_low = max(delta_high, cumulative), min(delta_low, cumulative)
        bar.update(volume=volume, delta=delta, cum_delta=cumulative, poc=max(levels, key=lambda k: sum(levels[k])), buy_imb=buy, sell_imb=sell, flags=flags)
    return bars


def _short(value: float) -> str:
    size = abs(value)
    if size >= 1e5:
        return f"{value / 1e5:.1f}L"
    return f"{value / 1e3:.1f}k" if size >= 1e3 else f"{value:.0f}"


def table(bars: Sequence[Mapping[str, Any]], step: float) -> str:
    keys = sorted({k for bar in bars for k in bar["levels"]}, reverse=True)
    head = "".join(f"<th>{b['time']}</th>" for b in bars)
    body = []
    for key in keys:
        cells = []
        for bar in bars:
            if key not in bar["levels"]:
                cells.append("<td></td>")
                continue
            sold, bought = bar["levels"][key]
            share = (bought - sold) / max(bought + sold, 1)
            colour = f"rgba({'34,197,94' if share >= 0 else '239,68,68'},{0.08 + 0.45 * abs(share):.2f})"
            left = f"<b class=s>{_short(sold)}</b>" if key in bar["sell_imb"] else _short(sold)
            right = f"<b class=b>{_short(bought)}</b>" if key in bar["buy_imb"] else _short(bought)
            cells.append(f"<td style='background:{colour}'{' class=poc' if key == bar['poc'] else ''}>{left} x {right}</td>")
        body.append(f"<tr><th>{key * step:.2f}</th>{''.join(cells)}</tr>")
    foot = []
    for label, key in (("Delta", "delta"), ("Max delta", "max_delta"), ("Min delta", "min_delta"), ("Cum. delta", "cum_delta"), ("Volume", "volume")):
        foot.append(f"<tr><th>{label}</th>" + "".join(f"<td class={'b' if b[key] >= 0 else 's'}>{_short(b[key])}</td>" for b in bars) + "</tr>")
    foot.append("<tr><th>Signals</th>" + "".join(f"<td class=f>{'<br>'.join(b['flags'])}</td>" for b in bars) + "</tr>")
    return f"<table><tr><th>Price</th>{head}</tr>{''.join(body)}{''.join(foot)}</table>"


def page(query: Mapping[str, str], root: Path = ROOT) -> str:
    days = sorted((p.name for p in (root / "data" / "ticks").glob("20??-??-??") if p.is_dir()), reverse=True)
    day = query.get("day") if query.get("day") in days else (days[0] if days else "")
    symbols = sorted(p.name[:-7] for p in (root / "data" / "ticks" / day).glob("*.csv.gz")) if day else []
    symbol = str(query.get("symbol") or "").upper()
    if symbol not in symbols:
        symbol = "RELIANCE" if "RELIANCE" in symbols else (symbols[0] if symbols else "")
    end = query.get("to") if re.fullmatch(r"\d\d:\d\d", str(query.get("to") or "")) else ""
    content, summary = "<p>No recorded ticks for this stock and day.</p>", ""
    ticks = read_ticks(root / "data" / "ticks" / day / f"{symbol}.csv.gz") if symbol else []
    if ticks:
        step = price_step(ticks)
        bars = [b for b in build(ticks, step) if not end or b["time"] <= end]
        if bars:
            content = table(bars[-SHOW_BARS:], step)
            last = bars[-1]
            summary = f"Close {last['close']:.2f} &middot; day delta {_short(last['cum_delta'])} &middot; price step {step:g}"
    options = lambda values, chosen: "".join(f"<option{' selected' if v == chosen else ''}>{html.escape(v)}</option>" for v in values)      # noqa: E731
    return f"""<!doctype html><html><head><meta charset=utf-8><title>Footprint {html.escape(symbol)}</title>{'' if end or day != (days[0] if days else '') else '<meta http-equiv=refresh content=60>'}
<style>body{{background:#070b16;color:#e7eefc;font:13px system-ui;margin:12px}}a{{color:#7dd3fc}}select,input,button{{background:#121a2d;color:#e7eefc;border:1px solid #27334d;border-radius:6px;padding:5px}}
.w{{overflow:auto}}table{{border-collapse:collapse;white-space:nowrap}}td,th{{border:1px solid #1e2a44;padding:2px 6px;text-align:center;font-size:12px}}th{{background:#0f1628}}
.poc{{outline:2px solid #facc15;outline-offset:-2px}}.b{{color:#4ade80}}.s{{color:#f87171}}.f{{color:#facc15;font-size:11px}}</style></head><body>
<p><a href="/">Dashboard</a></p><h2>Footprint {html.escape(symbol)} {html.escape(day)}</h2>
<form>Stock <select name=symbol>{options(symbols, symbol)}</select> Day <select name=day>{options(days, day)}</select> Up to <input name=to size=5 placeholder=15:30 value="{html.escape(end or '')}"> <button>Show</button></form>
<p>{summary}</p><div class=w>{content}</div>
<p>Each cell is <b class=s>sold</b> x <b class=b>bought</b>. Yellow box = busiest price (POC). Bold coloured number = 3 to 1 imbalance.<br>
An estimate from about one feed update a second. These signals have not been shown to predict price; treat them as something to watch, not a buy signal.</p></body></html>"""
