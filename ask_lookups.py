"""Exact answers for Ask APlus that need no language model (free, instant, cannot make anything up). Read-only.

    "have we traded FORTIS today?"      -> our paper trades in that stock for the day (open and closed), or a clear "no" with what the scanner did with it
    "check adani 2550 CE today"         -> that option's price through the day from Upstox 1-minute candles: open, high / low and their times, last, the path every 30 minutes, volume and
                                           open interest, a line chart, and whether we traded that contract

answer() returns None for anything else, and Ask APlus then falls back to the model (when ANTHROPIC_API_KEY is set). Only today, yesterday or a named date ("2 dec") can be asked for.
"""

from __future__ import annotations

import csv
import json
import re
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

ROOT = Path(__file__).resolve().parent
IST = timezone(timedelta(hours=5, minutes=30))
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
STOP = {"check", "show", "me", "today", "the", "of", "price", "prices", "for", "option", "options", "how", "did", "does", "go", "goes", "went", "was", "what", "is", "a", "chart", "see", "view",
        "yesterday", "in", "on", "at", "to", "our", "we", "have", "has", "trade", "traded", "get", "give", "its", "it", "strike", "call", "put", "path", "move", "moved", "full", "day", "whole"}
TRADE_WORDS = re.compile(r"\b(trad\w*|took|taken|take|enter\w*|bought|buy|position\w*|positions|did we|have we|do we)\b", re.I)
_MASTER: dict[str, Any] = {"at": 0.0, "rows": None}


def _f(v: Any) -> float:
    try:
        x = float(v)
        return x if x == x else 0.0
    except (TypeError, ValueError):
        return 0.0


def _norm(s: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(s).upper())


# ------------------------------------------------------------------------------------------------------------------ the day asked about
def parse_day(question: str, now: datetime) -> tuple[date, str]:
    """(day, label). Today unless the question says yesterday, an ISO date or 'd mon'."""
    today = now.date()
    q = question.lower()
    if "yesterday" in q:
        d = today - timedelta(days=1)
        while d.weekday() >= 5:
            d -= timedelta(days=1)
        return d, "yesterday"
    m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", q)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3))), "on that day"
        except ValueError:
            pass
    m = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b", q)
    if m:
        try:
            d = date(today.year, MONTHS[m.group(2)], int(m.group(1)))
            return (d if d <= today else date(today.year - 1, d.month, d.day)), "on that day"
        except ValueError:
            pass
    return today, "today"


# ------------------------------------------------------------------------------------------------------------------ our trades
def all_trades(root: Path = ROOT) -> list[dict[str, Any]]:
    """Every paper trade, open and closed (the journal's current trades override the history copy)."""
    by: dict[str, dict[str, Any]] = {}
    for path, key in ((root / "data" / "reports" / "paper_trade_history.json", None), (root / "data" / "intraday_movement" / "paper_trade_journal.json", "trades")):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        rows = raw.get(key, []) if key else (raw.get("paper_trades", raw) if isinstance(raw, Mapping) else raw)
        for t in rows or []:
            if isinstance(t, Mapping) and t.get("paper_trade_id"):
                by[str(t["paper_trade_id"])] = dict(t)
    return sorted(by.values(), key=lambda t: str(t.get("entry_time")))


def _hhmm(ts: Any) -> str:
    return str(ts or "")[11:16] or "?"


def _rs(v: Any) -> str:
    x = _f(v)
    return f"{'+' if x >= 0 else '-'}Rs {abs(x):,.0f}"


def describe_trade(t: Mapping[str, Any]) -> str:
    side = str(t.get("option_type") or "?")
    strike = _f(t.get("strike"))
    head = f"{_hhmm(t.get('entry_time'))} {side} {strike:g}" + (f" (expiry {t.get('expiry')})" if t.get("expiry") else "")
    if str(t.get("status")).upper() == "OPEN":
        return f"{head}: bought at {_f(t.get('entry_price')):.2f}, STILL OPEN"
    pct = (_f(t.get("exit_price")) / _f(t.get("entry_price")) - 1.0) * 100.0 if _f(t.get("entry_price")) > 0 else 0.0
    return (f"{head}: bought at {_f(t.get('entry_price')):.2f}, sold at {_f(t.get('exit_price')):.2f} ({_hhmm(t.get('exit_time'))}, {pct:+.1f}%), net {_rs(t.get('net_pnl'))}"
            f", exit {str(t.get('exit_reason') or '?').replace('_', ' ').lower()}")


def trades_answer(symbols: Sequence[str], day: date, label: str, root: Path = ROOT) -> str:
    trades = all_trades(root)
    lines: list[str] = []
    for sym in symbols:
        mine = [t for t in trades if t.get("symbol") == sym]
        today = [t for t in mine if str(t.get("entry_time"))[:10] == day.isoformat()]
        if today:
            net = sum(_f(t.get("net_pnl")) for t in today if str(t.get("status")).upper() == "CLOSED")
            lines.append(f"YES - {len(today)} paper trade{'s' if len(today) != 1 else ''} in {sym} {label} ({day:%d %b}):")
            lines += ["  - " + describe_trade(t) for t in today]
            if len(today) > 1:
                lines.append(f"  Closed trades together: {_rs(net)}")
            continue
        lines.append(f"NO - we have not traded {sym} {label} ({day:%d %b}).")
        sig = root / "data" / "missed_opportunities" / day.isoformat() / "signals.csv"
        try:
            with sig.open(encoding="utf-8", newline="") as h:
                seen = [r for r in csv.DictReader(h) if r.get("symbol") == sym]
        except (OSError, KeyError):
            seen = []
        if seen:
            lines += [f"  Scanner saw it: {r.get('direction')} signal first ready {str(r.get('first_ready'))[:5] or '?'} - {r.get('fate')} (best {r.get('best_pct')}%, close {r.get('close_pct')}% on the stock)" for r in seen[:4]]
        else:
            lines.append("  The scanner logged no entry-ready signal for it that day.")
        before = [t for t in mine if str(t.get('entry_time'))[:10] < day.isoformat()]
        if before:
            last = before[-1]
            lines.append(f"  Last time we traded it before then: {str(last.get('entry_time'))[:10]} ({last.get('option_type')} {_f(last.get('strike')):g}, net {_rs(last.get('net_pnl'))}).")
    lines.append("(Scanner paper trades only; Manual Paper trades are on their own page.)")
    return "\n".join(lines)


# ------------------------------------------------------------------------------------------------------------------ the instrument master
def master_rows(client: Any = None) -> list[dict[str, Any]]:
    if _MASTER["rows"] is not None and time.time() - _MASTER["at"] < 3600:
        return _MASTER["rows"]
    if client is None:
        from dotenv import load_dotenv

        load_dotenv(ROOT / ".env")
        from core.upstox_client import UpstoxClient

        client = UpstoxClient(priority="chart")
    rows = [r for r in client._load_master() if r.get("segment") == "NSE_FO" and r.get("instrument_type") in ("CE", "PE")]
    _MASTER["rows"], _MASTER["at"] = rows, time.time()
    return rows


def underlyings(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    return sorted({str(r.get("underlying_symbol") or "").upper() for r in rows if r.get("underlying_symbol")})


def expiry_of(row: Mapping[str, Any]) -> date | None:
    try:
        return datetime.fromtimestamp(float(row["expiry"]) / 1000.0, IST).date()
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        return None


def match_symbols(words: Sequence[str], universe: Sequence[str]) -> list[str]:
    """Stocks named by the words: an exact symbol first ('fortis'), else every symbol that starts with the word ('adani' -> ADANIENT, ADANIGREEN, ...). Two adjacent words are tried joined."""
    cands = [w for w in words if len(_norm(w)) >= 3 and w.lower() not in STOP]
    joined = [_norm(a + b) for a, b in zip(words, words[1:]) if a.lower() not in STOP and b.lower() not in STOP]
    uni = set(universe)
    for w in joined + [_norm(c) for c in cands]:
        if w in uni:
            return [w]
    for w in joined + [_norm(c) for c in cands]:
        if len(w) >= 4:
            hits = [u for u in universe if u.startswith(w)]
            if hits:
                return hits[:12]
    return []


# ------------------------------------------------------------------------------------------------------------------ option price path
OPTION_RE = re.compile(r"\b(\d{2,6}(?:\.\d+)?)\s*(CE|PE|CALL|PUT)\b", re.I)


def parse_option(question: str) -> dict[str, Any] | None:
    q = re.sub(r"(\d)(CE|PE)\b", r"\1 \2", question, flags=re.I)
    m = OPTION_RE.search(q)
    if not m:
        return None
    side = "CE" if m.group(2).upper() in ("CE", "CALL") else "PE"
    words = re.findall(r"[A-Za-z&\-]+", q[: m.start()])
    return {"strike": float(m.group(1)), "side": side, "words": words, "month": next((MONTHS[w[:3].lower()] for w in re.findall(r"[A-Za-z]+", q) if w[:3].lower() in MONTHS and len(w) >= 3 and w.lower() not in STOP and w.lower() in
                                                                                  {"jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec", "january", "february", "march", "april", "june", "july", "august",
                                                                                   "september", "october", "november", "december"}), None)}


def resolve_contract(rows: Sequence[Mapping[str, Any]], spec: Mapping[str, Any], day: date) -> tuple[Mapping[str, Any] | None, str]:
    """(master row, note) or (None, why not)."""
    uni = underlyings(rows)
    syms = match_symbols(spec["words"], uni)
    if not syms:
        return None, "I could not tell which stock you mean. Try the exchange name, for example: check ADANIENT 2550 CE today."
    side, strike = spec["side"], float(spec["strike"])
    have = [r for r in rows if str(r.get("underlying_symbol") or "").upper() in syms and r.get("instrument_type") == side and abs(_f(r.get("strike_price")) - strike) < 1e-6]
    if not have:
        one = syms[0]
        near = sorted({_f(r.get("strike_price")) for r in rows if str(r.get("underlying_symbol") or "").upper() == one and r.get("instrument_type") == side}, key=lambda k: abs(k - strike))[:6]
        return None, f"No {', '.join(syms[:4])} {strike:g} {side} contract exists. Nearest strikes for {one}: " + ", ".join(f"{k:g}" for k in sorted(near)) + "."
    owners = sorted({str(r.get("underlying_symbol")).upper() for r in have})
    if len(owners) > 1:
        return None, f"{strike:g} {side} exists for more than one stock ({', '.join(owners)}). Name the one you mean."
    exps = sorted({e for e in (expiry_of(r) for r in have) if e})
    pool = [e for e in exps if spec.get("month") is None or e.month == spec["month"]] or exps
    later = [e for e in pool if e >= day]
    chosen = later[0] if later else pool[-1]
    row = next(r for r in have if expiry_of(r) == chosen)
    note = f"expiry {chosen:%d %b %Y}" + (f" (other expiries: {', '.join(f'{e:%d %b}' for e in exps if e != chosen)})" if len(exps) > 1 else "")
    return row, note


def fetch_candles(client: Any, key: str, day: date, today: date) -> list[list[float]]:
    """1-minute candles of one day, oldest first: [time 'HH:MM', open, high, low, close, volume, open interest]."""
    if day >= today:
        body = client._get(f"/v3/historical-candle/intraday/{key}/minutes/1", {}, auth=False)
    else:
        body = client._get(f"/v3/historical-candle/{key}/minutes/1/{day.isoformat()}/{day.isoformat()}", {}, auth=False)
    out = []
    for c in (body.get("data") or {}).get("candles") or []:
        ts = datetime.fromisoformat(str(c[0]))
        if ts.date() == day:
            out.append([ts.strftime("%H:%M"), _f(c[1]), _f(c[2]), _f(c[3]), _f(c[4]), _f(c[5]), _f(c[6]) if len(c) > 6 else 0.0])
    return sorted(out, key=lambda r: r[0])


def summarize(candles: Sequence[Sequence[Any]]) -> dict[str, Any]:
    o, last = candles[0], candles[-1]
    hi = max(candles, key=lambda c: c[2])
    lo = min(candles, key=lambda c: c[3] if c[3] > 0 else 1e18)
    return {"open": o[1], "open_at": o[0], "high": hi[2], "high_at": hi[0], "low": lo[3], "low_at": lo[0], "last": last[4], "last_at": last[0], "volume": sum(c[5] for c in candles),
            "oi_first": o[6], "oi_last": last[6], "bars": len(candles)}


def path_points(candles: Sequence[Sequence[Any]], step_min: int = 30) -> list[tuple[str, float]]:
    out, nxt = [], -1
    for c in candles:
        hh, mm = int(c[0][:2]), int(c[0][3:])
        t = hh * 60 + mm
        if t >= nxt:
            out.append((c[0], c[4]))
            nxt = t + step_min
    if candles and out[-1][0] != candles[-1][0]:
        out.append((candles[-1][0], candles[-1][4]))
    return out


def option_answer(question: str, now: datetime, root: Path = ROOT, client: Any = None, master: Sequence[Mapping[str, Any]] | None = None) -> dict[str, Any] | None:
    spec = parse_option(question)
    if spec is None:
        return None
    day, label = parse_day(question, now)
    try:
        rows = list(master) if master is not None else master_rows(client)
    except Exception as exc:                                # noqa: BLE001
        return {"ok": False, "answer": f"The instrument list is not available right now ({type(exc).__name__}). Try again in a moment."}
    row, note = resolve_contract(rows, spec, day)
    if row is None:
        return {"ok": False, "answer": note}
    sym, strike, side = str(row["underlying_symbol"]).upper(), _f(row.get("strike_price")), row["instrument_type"]
    try:
        if client is None:
            from dotenv import load_dotenv

            load_dotenv(root / ".env")
            from core.upstox_client import UpstoxClient

            client = UpstoxClient(priority="chart")
        candles = fetch_candles(client, row["instrument_key"], day, now.date())
    except Exception as exc:                                # noqa: BLE001
        return {"ok": False, "answer": f"{sym} {strike:g} {side}: the price history could not be fetched ({type(exc).__name__}: {str(exc)[:100]}). Try again in a moment."}
    if not candles:
        return {"ok": False, "answer": f"{sym} {strike:g} {side} ({note}): no price candles for {day:%d %b} - it may not have traded, or the market was closed that day."}
    s = summarize(candles)
    chg = (s["last"] / s["open"] - 1.0) * 100.0 if s["open"] else 0.0
    lines = [f"{sym} {strike:g} {side} ({note}) - {label}, {day:%a %d %b}:",
             f"- Opened {s['open']:.2f} at {s['open_at']}; high {s['high']:.2f} at {s['high_at']} ({(s['high'] / s['open'] - 1) * 100:+.1f}% from open); low {s['low']:.2f} at {s['low_at']} ({(s['low'] / s['open'] - 1) * 100:+.1f}%).",
             f"- {'Last' if day >= now.date() else 'Closed'} {s['last']:.2f} at {s['last_at']}: {chg:+.1f}% from the open, {(s['last'] / s['high'] - 1) * 100:+.1f}% from the high.",
             f"- Volume {s['volume']:,.0f}" + (f"; open interest {s['oi_first']:,.0f} -> {s['oi_last']:,.0f} ({(s['oi_last'] / s['oi_first'] - 1) * 100:+.1f}%)" if s["oi_first"] > 0 and s["oi_last"] > 0 else "") + f"; {s['bars']} one-minute bars.",
             "- Through the day: " + "  |  ".join(f"{t} {p:.2f}" for t, p in path_points(candles))]
    ours = [t for t in all_trades(root) if t.get("symbol") == sym and str(t.get("entry_time"))[:10] == day.isoformat() and t.get("option_type") == side and abs(_f(t.get("strike")) - strike) < 1e-6]
    if ours:
        lines.append("We traded this contract:")
        lines += ["  - " + describe_trade(t) for t in ours]
    lines.append("(Upstox 1-minute candles; the prices are last-traded, not bid or ask.)")
    chart = {"title": f"{sym} {strike:g} {side}  {day:%d %b}", "points": [[c[0], c[4]] for c in candles], "high": [s["high_at"], s["high"]], "low": [s["low_at"], s["low"]],
             "marks": [[_hhmm(t.get("entry_time")), _f(t.get("entry_price")), "in"] for t in ours] + [[_hhmm(t.get("exit_time")), _f(t.get("exit_price")), "out"] for t in ours if t.get("exit_time")]}
    return {"ok": True, "answer": "\n".join(lines), "chart": chart, "as_of": f"{day.isoformat()}T{s['last_at']}", "usd": 0, "spent_today": 0, "cap": 0, "model": "exact lookup (no model)"}


# ------------------------------------------------------------------------------------------------------------------ entry point
def trade_answer(question: str, now: datetime, root: Path = ROOT, universe: Sequence[str] | None = None) -> dict[str, Any] | None:
    if not TRADE_WORDS.search(question):
        return None
    words = re.findall(r"[A-Za-z0-9&\-]+", question)
    if universe is None:
        import ask_aplus

        universe = [r.get("symbol", "") for r in (ask_aplus.load_market_watch(root).get("rows") or []) if r.get("symbol")]
    syms = match_symbols(words, universe)
    if not syms:
        return None
    day, label = parse_day(question, now)
    return {"ok": True, "answer": trades_answer(syms, day, label, root), "as_of": now.isoformat(timespec="seconds"), "usd": 0, "spent_today": 0, "cap": 0, "model": "exact lookup (no model)"}


def answer(question: str, now: datetime | None = None, root: Path = ROOT) -> dict[str, Any] | None:
    now = now or datetime.now(IST)
    try:
        return option_answer(question, now, root) or trade_answer(question, now, root)
    except Exception:                                       # noqa: BLE001 - a lookup problem must fall back to the normal assistant, never break it
        return None
