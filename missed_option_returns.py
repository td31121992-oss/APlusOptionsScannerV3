"""What the ATM and one-strike-OTM options of every scanner signal did after the signal (read-only, hindsight).

    python missed_option_returns.py [--day YYYY-MM-DD]

For each stock/direction in data/missed_opportunities/<day>/signals.csv this fetches the 5-minute candles of the
near-month ATM and next-OTM option from Dhan (one read-only call each, ~1.4 calls/s), assumes entry at the first
candle after the signal plus 1%, and records best / worst / close return, when +30% was first reached, whether
a 25% stop would have been hit first, and option MFE over the first 5 / 15 / 30 minutes after the modeled entry.
Writes option_returns.json and option_returns.md next to the day's report.
These are best-case, hindsight numbers - not achievable P&L.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
ENTRY_SLIP = 1.01
RATE_SLEEP = 0.7


def option_metrics(candles: list[dict], ready_minute: int, target: float = 0.30, stop: float = 0.25) -> dict[str, Any] | None:
    """candles: [{'minute': minutes since midnight, 'high','low','close'}] in time order."""
    after = [c for c in candles if c["minute"] >= ready_minute]
    if len(after) < 2 or after[0]["close"] <= 0:
        return None
    entry = after[0]["close"] * ENTRY_SLIP
    rest = after[1:]
    best = max(c["high"] for c in rest) / entry - 1
    worst = min(c["low"] for c in rest) / entry - 1
    horizon_mfe: dict[str, float | None] = {}
    for minutes in (5, 15, 30):
        window = rest[: minutes // 5]
        horizon_mfe[f"mfe_{minutes}m_pct"] = round((max(c["high"] for c in window) / entry - 1) * 100, 1) if window else None
    t_hit, stop_first = None, None
    for c in rest:
        if c["low"] <= entry * (1 - stop) and t_hit is None:
            stop_first = True
        if c["high"] >= entry * (1 + target):
            t_hit = c["minute"]
            stop_first = bool(stop_first)
            break
    return {"entry": round(entry, 2), "best": round(best * 100, 1), "worst": round(worst * 100, 1), **horizon_mfe,
            "close": round((rest[-1]["close"] / entry - 1) * 100, 1),
            "t_target": f"{t_hit // 60:02d}:{t_hit % 60:02d}" if t_hit is not None else "", "stop_first": stop_first}


def summarize(rows: list[dict]) -> list[dict]:
    out = []
    for kind in ("ATM", "OTM1"):
        sel = [r for r in rows if r["kind"] == kind]
        if not sel:
            continue
        hitters = [r for r in sel if r["best"] >= 30]
        out.append({"kind": kind, "n": len(sel), "hit30": len(hitters), "hit40": sum(r["best"] >= 40 for r in sel),
                    "hit100": sum(r["best"] >= 100 for r in sel), "close30": sum(r["close"] >= 30 for r in sel),
                    "stop_first_of_hitters": sum(1 for r in hitters if r.get("stop_first")),
                    "fell_25": sum(r["worst"] <= -25 for r in sel)})
    return out


def render(day: str, rows: list[dict]) -> str:
    lines = [f"# Option returns of today's signals - {day}", "",
             "Hindsight, best-case: entry = first 5-min candle after the signal +1%. Not achievable P&L.", ""]
    for s in summarize(rows):
        lines.append(f"- **{s['kind']}** ({s['n']} options): reached +30% {s['hit30']} | +40% {s['hit40']} | +100% {s['hit100']} | "
                     f"closed the day at +30% or more {s['close30']} | of the +30% hitters, a 25% stop would have hit first in "
                     f"{s['stop_first_of_hitters']} | fell to -25% at some point {s['fell_25']}")
    by_fate: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        if r["kind"] == "ATM":
            by_fate[r["fate"].split(":")[0]].append(r)
    lines += ["", "## ATM option MFE by decision at the time", "",
              "MFE horizons start after modeled option entry: the first 5-minute candle after the signal, plus 1%.",
              "| fate | n | median MFE +5m | median MFE +15m | median MFE +30m | reached +10% by +30m |",
              "|---|---:|---:|---:|---:|---:|"]
    for fate, v in sorted(by_fate.items(), key=lambda kv: -len(kv[1])):
        medians = []
        for field in ("mfe_5m_pct", "mfe_15m_pct", "mfe_30m_pct"):
            values = sorted(float(r[field]) for r in v if r.get(field) is not None)
            medians.append(f"{values[len(values) // 2]:+.1f}%" if values else "-")
        hit10_30 = sum(1 for r in v if r.get("mfe_30m_pct") is not None and float(r["mfe_30m_pct"]) >= 10)
        lines.append(f"| {fate} | {len(v)} | {medians[0]} | {medians[1]} | {medians[2]} | {hit10_30} |")
    top = sorted((r for r in rows if r["kind"] == "ATM"), key=lambda r: -r["best"])[:12]
    lines += ["", "## Best ATM options", "", "| symbol | dir | ready | strike | best | worst | close | +30% at | fate |", "|---|---|---|---|---:|---:|---:|---|---|"]
    lines += [f"| {r['symbol']} | {r['dir'][:4]} | {r['ready']} | {r['strike']:g} | {r['best']:+.0f}% | {r['worst']:+.0f}% | "
              f"{r['close']:+.0f}% | {r['t_target'] or '-'} | {r['fate']} |" for r in top]
    return "\n".join(lines) + "\n"


def run(day: str, root: Path = ROOT) -> Path | None:
    sig_path = root / "data" / "missed_opportunities" / day / "signals.csv"
    if not sig_path.exists():
        return None
    import pandas as pd
    import requests
    from dotenv import load_dotenv

    sys.path.insert(0, str(root))
    load_dotenv(root / ".env")
    from core import market_data

    upstox = market_data.upstox_only()                      # Dhan plan expired (3 Nov 2026): option candles come from Upstox
    headers: dict[str, str] = {}
    if not upstox:
        from dhan_auth import resolve_access_token

        cid = os.getenv("DHAN_CLIENT_ID", "").strip()
        token = resolve_access_token(project_root=root, client_id=cid, env_token=os.getenv("DHAN_ACCESS_TOKEN", "").strip())
        headers = {"access-token": token, "client-id": cid, "Accept": "application/json", "Content-Type": "application/json"}
    signals = list(csv.DictReader(sig_path.open(encoding="utf-8")))
    master = pd.read_csv(root / "data" / "cache" / "api-scrip-master-detailed.csv", low_memory=False,
                         usecols=["SECURITY_ID", "INSTRUMENT", "UNDERLYING_SYMBOL", "SM_EXPIRY_DATE", "STRIKE_PRICE", "OPTION_TYPE"])
    master = master[master.INSTRUMENT == "OPTSTK"].copy()
    master["exp"] = master.SM_EXPIRY_DATE.astype(str).str[:10]
    session, last = requests.Session(), [0.0]

    def fetch(security_id: int) -> list[dict]:
        if upstox:
            d = market_data.chart_call("charts/intraday", {"securityId": str(security_id), "exchangeSegment": "NSE_FNO", "instrument": "OPTSTK", "interval": "5",
                                                          "fromDate": f"{day} 09:00:00", "toDate": f"{(date.fromisoformat(day) + timedelta(days=1)).isoformat()} 15:30:00"}) or {}
            idx = pd.to_datetime(d.get("timestamp") or [], unit="s", utc=True).tz_convert("Asia/Kolkata")
            return [{"minute": t.hour * 60 + t.minute, "high": float(h), "low": float(lo), "close": float(c)}
                    for t, h, lo, c in zip(idx, d.get("high", []), d.get("low", []), d.get("close", []))
                    if t.date().isoformat() == day]
        for attempt in range(4):
            time.sleep(max(0.0, RATE_SLEEP - (time.time() - last[0])))
            last[0] = time.time()
            r = session.post("https://api.dhan.co/v2/charts/intraday", headers=headers, timeout=30, json={
                "securityId": str(security_id), "exchangeSegment": "NSE_FNO", "instrument": "OPTSTK", "interval": "5",
                "oi": False, "fromDate": f"{day} 09:00:00", "toDate": f"{(date.fromisoformat(day) + timedelta(days=1)).isoformat()} 15:30:00"})
            if r.status_code == 429:
                time.sleep(3 * (attempt + 1))
                continue
            if r.status_code != 200:
                return []
            d = r.json()
            idx = pd.to_datetime(d.get("timestamp") or [], unit="s", utc=True).tz_convert("Asia/Kolkata")
            return [{"minute": t.hour * 60 + t.minute, "high": float(h), "low": float(lo), "close": float(c)}
                    for t, h, lo, c in zip(idx, d.get("high", []), d.get("low", []), d.get("close", []))
                    if t.date().isoformat() == day]
        return []

    rows: list[dict] = []
    for s in signals:
        sym, direction = s["symbol"], s["direction"]
        side = "CE" if direction == "BULLISH" else "PE"
        sub = master[(master.UNDERLYING_SYMBOL == sym) & (master.OPTION_TYPE == side)]
        expiries = sorted(e for e in sub.exp.unique() if e >= day)
        if not expiries:
            continue
        sub = sub[sub.exp == expiries[0]]
        strikes = sorted(sub.STRIKE_PRICE.unique())
        spot = float(s["entry_price"])
        atm = min(strikes, key=lambda k: abs(k - spot))
        i = strikes.index(atm)
        otm = strikes[min(i + 1, len(strikes) - 1)] if side == "CE" else strikes[max(i - 1, 0)]
        hh, mm = (int(x) for x in s["first_ready"].split(":"))
        for kind, strike in (("ATM", atm), ("OTM1", otm)):
            candles = fetch(int(sub[sub.STRIKE_PRICE == strike].iloc[0].SECURITY_ID))
            m = option_metrics(candles, hh * 60 + mm)
            if m:
                rows.append({"symbol": sym, "dir": direction, "fate": s["fate"], "ready": s["first_ready"],
                             "strike": strike, "kind": kind, **m})
    folder = root / "data" / "missed_opportunities" / day
    (folder / "option_returns.json").write_text(json.dumps(rows), encoding="utf-8")
    (folder / "option_returns.md").write_text(render(day, rows), encoding="utf-8")
    try:                                                   # cumulative late-rule scorecard (shadow report); must never break this job
        import rule_scorecard

        rule_scorecard.write(root)
    except Exception:                                      # noqa: BLE001
        pass
    try:                                                   # chart-pattern outcome log (research only); must never break this job
        import pattern_log

        pattern_log.run(day, root)
    except Exception:                                      # noqa: BLE001
        pass
    try:                                                   # key-level push report over every signal (research only)
        import key_level

        key_level.write(root)
    except Exception:                                      # noqa: BLE001
        pass
    try:                                                   # intraday scans true at entry, cumulative (research only)
        import scan_review

        scan_review.write(root)
    except Exception:                                      # noqa: BLE001
        pass
    try:                                                   # choppiness shadow replay over every past signal (research only)
        import chop_review

        chop_review.write(root)
    except Exception:                                      # noqa: BLE001
        pass
    try:                                                   # put side: relax the A+ late rules 10:00-13:00? standing shadow test
        import put_late_review

        put_late_review.write(root)
    except Exception:                                      # noqa: BLE001
        pass
    try:                                                   # put-side continuation shadow list for the day (research only)
        import put_continuation

        put_continuation.run(day, root)
    except Exception:                                      # noqa: BLE001
        pass
    try:                                                   # pivot-zone / level-break review (research only)
        import pivot_review

        pivot_review.run(day, root)
    except Exception:                                      # noqa: BLE001
        pass
    try:                                                   # falling-sector put leaders shadow list (research only)
        import sector_leader_puts

        sector_leader_puts.run(day, root)
    except Exception:                                      # noqa: BLE001
        pass
    try:                                                   # big movers we did not trade (research only)
        import big_movers_review

        big_movers_review.run(day, root)
    except Exception:                                      # noqa: BLE001
        pass
    try:                                                   # early-mover shadow list (research only)
        import early_movers

        early_movers.run(day, root)
    except Exception:                                      # noqa: BLE001
        pass
    try:                                                   # candidate entry-gate review on every signal (research only)
        import gate_review

        gate_review.run(day, root)
    except Exception:                                      # noqa: BLE001
        pass
    try:                                                   # earlier-entry shadow: first flag vs real entry (research only)
        import early_entry_review

        early_entry_review.run(day, root)
    except Exception:                                      # noqa: BLE001
        pass
    try:                                                   # which wait (A+ / V2 / pending) costs the most, from the per-signal snapshots (research only)
        import wait_cost_review

        wait_cost_review.run(day, root)
    except Exception:                                      # noqa: BLE001
        pass
    try:                                                   # keep tomorrow's event calendar and measure today's event reactions (research only)
        import event_reaction_review

        event_reaction_review.archive(root)
        event_reaction_review.run(day, root)
    except Exception:                                      # noqa: BLE001
        pass
    try:                                                   # how the pre-market news focus list did today (research only)
        import premarket_focus

        premarket_focus.review(day, root)
    except Exception:                                      # noqa: BLE001
        pass
    try:                                                   # how other tools' picks did, next to ours (research only)
        import external_picks

        external_picks.run(day, root)
    except Exception:                                      # noqa: BLE001
        pass
    try:                                                   # order-flow candles from the recorded ticks (research only)
        import footprint_lite

        footprint_lite.run(day, root)
    except Exception:                                      # noqa: BLE001
        pass
    try:                                                   # sector-rotation (RRG) alignment vs paper-trade results, shadow review (see rrg_review.py)
        import rrg_review

        rrg_review.run(day, root)
    except Exception:                                      # noqa: BLE001
        pass
    try:                                                   # tick burst detector events vs strict option outcomes, shadow review (see tick_event_review.py)
        import tick_event_review

        tick_event_review.run(day, root)
    except Exception:                                      # noqa: BLE001
        pass
    try:                                                   # relative-strength board: latency, decision quality, paper trades vs the board (see rs_replay.py)
        import rs_replay

        rs_replay.run(day, root)
    except Exception:                                      # noqa: BLE001
        pass
    try:                                                   # could the paper fills really have happened? tick-level book check (see fill_tick_check.py)
        import fill_tick_check

        fill_tick_check.run(root)
    except Exception:                                      # noqa: BLE001
        pass
    try:                                                   # what the stocks did after each candle story label (see candle_story.py)
        import candle_story

        candle_story.run(day, root)
    except Exception:                                      # noqa: BLE001
        pass
    try:                                                   # profit in rupees after entry, trade by trade (see rupee_report.py)
        import rupee_report

        rupee_report.run(day, root)
    except Exception:                                      # noqa: BLE001
        pass
    try:                                                   # classify every stock's day and rebuild the personality profiles (see stock_study.py)
        import stock_study

        stock_study.run(day, root)
    except Exception:                                      # noqa: BLE001
        pass
    try:                                                   # next-morning gap watch: after-close filings and yesterday's stretch against the gap that came (see gap_watch.py)
        import gap_watch

        gap_watch.run(day, root)
    except Exception:                                      # noqa: BLE001
        pass
    try:                                                   # auction-market-theory events against what the stocks did next (see amt_profile.py)
        import amt_profile

        amt_profile.run(day, root)
    except Exception:                                      # noqa: BLE001
        pass
    try:                                                   # buy/sell-volume (delta) flips against what the stocks did next (see delta_flow.py)
        import delta_flow

        delta_flow.run(day, root)
    except Exception:                                      # noqa: BLE001
        pass
    try:                                                   # chart-opportunity flags against what the stocks did next (see chart_opportunity.py)
        import chart_opportunity

        chart_opportunity.run(day, root)
    except Exception:                                      # noqa: BLE001
        pass
    try:                                                   # event-day momentum signals held back by the "too late" rules, and how they did (see event_momentum.py)
        import event_momentum

        event_momentum.run(day, root)
    except Exception:                                      # noqa: BLE001
        pass
    try:                                                   # how the shadow ML scores did against the day's candidates (see ml_shadow.py)
        import ml_shadow

        ml_shadow.run(day, root)
    except Exception:                                      # noqa: BLE001
        pass
    try:                                                   # would releasing the late / pivot waits on still-trending stocks have caught the big option moves (see late_runner.py)
        import late_runner
        late_runner.run(day, root)
    except Exception:                                      # noqa: BLE001 - a review failing never stops the others
        pass
    try:                                                   # how far each traded option had already run when we bought it (see option_runup.py)
        import option_runup
        option_runup.run(day, root)
    except Exception:                                      # noqa: BLE001 - a review failing never stops the others
        pass
    try:                                                   # results filed in market hours and the stock's spike afterwards (see results_spike.py)
        import results_spike
        results_spike.run([day], root)
    except Exception:                                      # noqa: BLE001 - a review failing never stops the others
        pass
    try:                                                   # would a confirmed news spike have excused the overextension check (see news_spike_exception.py)
        import news_spike_exception
        news_spike_exception.run([day], root)
    except Exception:                                      # noqa: BLE001 - a review failing never stops the others
        pass
    try:                                                   # the day's results stocks: path, alerts and summary (see results_day_watch.py)
        import results_day_watch
        results_day_watch.run(day, root)
    except Exception:                                      # noqa: BLE001 - a review failing never stops the others
        pass
    try:                                                   # the A+ gate with the late rules switched off, on the recorded snapshots (see gate_whatif.py)
        import gate_whatif
        gate_whatif.run(day, root)
    except Exception:                                      # noqa: BLE001 - a review failing never stops the others
        pass
    try:                                                   # the breakout / breakdown rule (PDH / opening range, volume, VWAP, EMA, RSI, gap) replayed on the day's candles (see breakout_rule_shadow.py)
        import breakout_rule_shadow
        breakout_rule_shadow.run([day], root)
    except Exception:                                      # noqa: BLE001 - a review failing never stops the others
        pass
    try:                                                   # cluster (footprint) features at each level break: stacked imbalances, point of control (see cluster_shadow.py)
        import cluster_shadow
        cluster_shadow.run([day], root)
    except Exception:                                      # noqa: BLE001 - a review failing never stops the others
        pass
    try:                                                   # every shadow rule side by side (see shadow_scoreboard.py)
        import shadow_scoreboard

        shadow_scoreboard.run(day, root)
    except Exception:                                      # noqa: BLE001
        pass
    return folder


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--day", default=date.today().isoformat())
    args = ap.parse_args()
    folder = run(args.day)
    print(f"{args.day}: {'no signals file' if folder is None else folder}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
