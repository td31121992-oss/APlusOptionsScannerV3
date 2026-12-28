"""Results-day paper shadow (PAPER ONLY - records what a fixed rule would have done, places no orders, touches no scanner file).

    .venv\\Scripts\\python results_day_shadow.py        # after the close; also catches up any missed day whose option contracts still exist

Rule (registered 28 Dec 2026, before the January results season):
  stocks that had results since the previous trading day; if the stock moved 0.5% or more from the 09:15 open by 09:30, follow that direction:
  buy the at-the-money option (CE for up, PE for down, nearest expiry after the day) at the 09:30 price and sell at 15:10.
  2.5% is taken off the option and 0.25% off the stock move for costs.

Pass mark (set now): at least 50 cases, and both the stock move and the option return still above zero after costs with the 2 best days removed.
Why: in Oct-Nov 2026 such cases moved +0.78% to 15:10 against +0.10% for other stocks - but that was one season of 15 days, so it proves nothing yet.

Files: data/results_day_shadow/ledger.json and latest.md.
"""

from __future__ import annotations

import csv
import glob
import gzip
import json
import os
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterable, Mapping

from trading_calendar import is_trading_day

ROOT = Path(__file__).resolve().parent
FOLDER = ROOT / "data" / "results_day_shadow"
LEDGER = FOLDER / "ledger.json"
REPORT = FOLDER / "latest.md"
START = date(2026, 12, 29)                  # only days from here on count: nothing earlier is forward evidence
MIN_MOVE_PCT = 0.5
STOCK_COST_PCT, OPTION_COST_PCT = 0.25, 2.5
PASS_CASES = 50

Minutes = Mapping[str, tuple[float, float]]      # "HH:MM" -> (open, close) of that 1-minute candle


def previous_trading_day(day: date) -> date:
    before = day - timedelta(days=1)
    while not is_trading_day(before)[0]:
        before -= timedelta(days=1)
    return before


def reporting_stocks(events: Iterable[tuple[str, str, str]], day: date) -> list[str]:
    """Stocks with results dated from the previous trading day up to yesterday (weekend and holiday filings count)."""
    first, last = previous_trading_day(day).isoformat(), (day - timedelta(days=1)).isoformat()
    return sorted({symbol for symbol, when, text in events if "RESULT" in text.upper() and first <= when <= last})


def _exit_price(prices: Minutes) -> float | None:
    """Close of the last candle that ends by 15:10; None when trading data stops long before that."""
    late = [m for m in prices if "14:55" <= m <= "15:09"]
    return prices[max(late)][1] if late else None


def stock_result(prices: Minutes) -> dict[str, Any] | None:
    signal = [m for m in prices if "09:25" <= m <= "09:29"]
    exit_price = _exit_price(prices)
    if "09:15" not in prices or "09:30" not in prices or not signal or exit_price is None:
        return None
    opened, at_signal, entry = prices["09:15"][0], prices[max(signal)][1], prices["09:30"][0]
    move = (at_signal / opened - 1) * 100
    if abs(move) < MIN_MOVE_PCT - 1e-9:
        return None
    side = 1 if move > 0 else -1
    return {"direction": "UP" if side > 0 else "DOWN", "first_move_pct": move, "signal_price": at_signal, "stock_entry": entry,
            "stock_exit": exit_price, "stock_pct": (exit_price / entry - 1) * 100 * side}


def option_result(prices: Minutes) -> dict[str, Any] | None:
    entry_minutes = [m for m in prices if "09:30" <= m <= "09:34"]
    exit_price = _exit_price(prices)
    if not entry_minutes or exit_price is None:
        return None
    entry = prices[min(entry_minutes)][0]
    if entry <= 0:
        return None
    return {"option_entry": entry, "option_exit": exit_price, "option_pct": (exit_price / entry - 1) * 100 - OPTION_COST_PCT}


def verdict(cases: list[dict[str, Any]]) -> dict[str, Any]:
    """Averages after cost with the 2 best days (by summed stock move, and by summed option return) left out."""

    def without_best_days(key: str, cost: float) -> float | None:
        rows = [(c["day"], c[key] - cost) for c in cases if c.get(key) is not None]
        total: dict[str, float] = {}
        for day, value in rows:
            total[day] = total.get(day, 0.0) + value
        best = set(sorted(total, key=total.get, reverse=True)[:2])
        rest = [value for day, value in rows if day not in best]
        return sum(rest) / len(rest) if rest else None

    stock = without_best_days("stock_pct", STOCK_COST_PCT)
    option = without_best_days("option_pct", 0.0)            # option_pct is already after cost
    ready = len(cases) >= PASS_CASES
    return {"cases": len(cases), "ready": ready, "stock_without_best_days": stock, "option_without_best_days": option,
            "passed": ready and (stock or 0) > 0 and (option or 0) > 0}


# ------------------------------------------------------------------ data
def load_events() -> list[tuple[str, str, str]]:
    events: list[tuple[str, str, str]] = []
    for name in glob.glob(str(ROOT / "data" / "event_calendar" / "*.csv")):
        with open(name, encoding="utf-8-sig", errors="replace", newline="") as handle:
            for row in csv.DictReader(handle):
                events.append((str(row.get("symbol") or ""), str(row.get("event_date") or ""), f"{row.get('event_type')} {row.get('notes')}"))
    return events


class Market:
    """1-minute candles from Upstox, at low priority so the scanner keeps its request share."""

    def __init__(self) -> None:
        from dotenv import load_dotenv

        load_dotenv(ROOT / ".env")
        from core.upstox_client import UpstoxClient, priority_scope
        from order_book_recorder import _universe

        self.client, self.scope, self.universe = UpstoxClient(), priority_scope, _universe()
        with gzip.open(ROOT / "data" / "cache" / "upstox_NSE.json.gz") as handle:
            master = json.load(handle)
        self.options = [x for x in master if x.get("segment") == "NSE_FO" and x.get("instrument_type") in ("CE", "PE")]

    def _minutes(self, key: str, day: date) -> Minutes:
        path = (f"/v3/historical-candle/intraday/{key}/minutes/1" if day == date.today()
                else f"/v3/historical-candle/{key}/minutes/1/{day.isoformat()}/{day.isoformat()}")
        for attempt in range(3):
            try:
                with self.scope("low"):
                    body = self.client._get(path, {}, auth=False)
                candles = (body.get("data") or {}).get("candles") or []
                return {str(c[0])[11:16]: (float(c[1]), float(c[4])) for c in candles if str(c[0])[:10] == day.isoformat()}
            except Exception:                                    # noqa: BLE001 - retried, then reported as missing
                time.sleep(3.0 * (attempt + 1))
        raise RuntimeError(f"no 1-minute candles for {key} on {day}")

    def stock(self, symbol: str, day: date) -> Minutes:
        return self._minutes(self.client.instrument_key("NSE_EQ", self.universe[symbol]), day)

    def option(self, symbol: str, day: date, price: float, side: str) -> tuple[str, Minutes] | None:
        chain = [(datetime.fromtimestamp(x["expiry"] / 1000).date(), float(x["strike_price"]), x["instrument_key"])
                 for x in self.options if x.get("underlying_symbol") == symbol and x.get("instrument_type") == side]
        later = [c for c in chain if c[0] > day]
        if not later:
            return None
        expiry = min(c[0] for c in later)
        _, strike, key = min((c for c in later if c[0] == expiry), key=lambda c: abs(c[1] - price))
        return f"{strike:g} {side} {expiry.isoformat()}", self._minutes(key, day)


def run_day(market: Any, events: list[tuple[str, str, str]], day: date) -> list[dict[str, Any]]:
    cases = []
    for symbol in reporting_stocks(events, day):
        if symbol not in market.universe:
            continue
        stock = stock_result(market.stock(symbol, day))
        if not stock:
            continue
        case = {"day": day.isoformat(), "symbol": symbol, **stock, "contract": None, "option_entry": None, "option_exit": None, "option_pct": None}
        picked = market.option(symbol, day, stock["signal_price"], "CE" if stock["direction"] == "UP" else "PE")
        if picked:
            case["contract"] = picked[0]
            case.update(option_result(picked[1]) or {})
        cases.append(case)
    return cases


def report(cases: list[dict[str, Any]], days_done: list[str]) -> str:
    v = verdict(cases)
    lines = ["# Results-day paper shadow", "",
             "Paper only. Day after results, follow a 0.5%+ first 15 minutes: at-the-money option from 09:30 to 15:10.", "",
             f"Days checked: {len(days_done)}. Cases: {v['cases']} of the {PASS_CASES} needed to judge."]
    if cases:
        options = [c["option_pct"] for c in cases if c["option_pct"] is not None]
        lines.append(f"Average stock move after cost {sum(c['stock_pct'] for c in cases) / len(cases) - STOCK_COST_PCT:+.2f}%"
                     + (f"; average option return after cost {sum(options) / len(options):+.1f}% ({len(options)} priced)." if options else "."))
        lines.append(f"Without the 2 best days: stock {v['stock_without_best_days'] or 0:+.2f}%, option {v['option_without_best_days'] or 0:+.1f}%."
                     + (f" VERDICT: {'PASSED' if v['passed'] else 'NOT PASSED'}." if v["ready"] else ""))
        lines += ["", "| Day | Stock | Side | First 15 min | Stock to 15:10 | Contract | Option entry | Exit | Option after cost |", "|---|---|---|---|---|---|---|---|---|"]
        for c in reversed(cases):
            option = f"{c['option_entry']} | {c['option_exit']} | {c['option_pct']:+.1f}%" if c["option_pct"] is not None else "- | - | -"
            lines.append(f"| {c['day']} | {c['symbol']} | {c['direction']} | {c['first_move_pct']:+.2f}% | {c['stock_pct']:+.2f}% | {c['contract'] or '-'} | {option} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    now = datetime.now()
    state = json.loads(LEDGER.read_text(encoding="utf-8")) if LEDGER.exists() else {"days": [], "cases": []}
    last = now.date() if (now.hour, now.minute) >= (15, 35) else now.date() - timedelta(days=1)
    pending = [d for d in (START + timedelta(days=i) for i in range((last - START).days + 1)) if is_trading_day(d)[0] and d.isoformat() not in state["days"]]
    events = load_events()
    market = Market() if any(reporting_stocks(events, d) for d in pending) else None
    for day in pending:
        state["cases"] += run_day(market, events, day) if reporting_stocks(events, day) else []
        state["days"].append(day.isoformat())
        FOLDER.mkdir(parents=True, exist_ok=True)
        temporary = LEDGER.with_suffix(".tmp")
        temporary.write_text(json.dumps(state, indent=1), encoding="utf-8")
        os.replace(temporary, LEDGER)
    FOLDER.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(report(state["cases"], state["days"]), encoding="utf-8")
    print(report(state["cases"], state["days"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
