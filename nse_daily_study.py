"""Do yesterday's NSE end-of-day numbers (futures open interest build-up, delivery %, option put/call OI) tell us anything about the NEXT day's move? RESEARCH ONLY.
Run: python nse_daily_study.py  -> data/shadow_rules/nse_daily_study.md

Source: data/nse_daily/summary/<day>.csv (every F&O stock: close, previous close, futures OI and its change, delivery %, call / put OI and premium). For each rule, on day D, the move that counts is the
NEXT trading day's close-to-close return of the stock MINUS that day's median stock return (so a market-wide up or down day cancels), counted in the direction the rule predicts. A rule only counts when its
average is above zero in BOTH halves of the dates and the day-by-day t statistic is above 2. Days around a futures roll (expiry change or OI change over 60%) are skipped.
"""
from __future__ import annotations

import csv
import statistics as st
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "data" / "shadow_rules" / "nse_daily_study.md"


def _f(v):
    try:
        x = float(v)
        return x if x == x else None
    except (TypeError, ValueError):
        return None


def load() -> dict[str, dict[str, dict]]:
    base = ROOT / "data" / "nse_daily" / "summary"
    out: dict[str, dict[str, dict]] = {}
    for p in sorted(base.glob("20??-??-??.csv")):
        try:
            with p.open(encoding="utf-8", newline="") as h:
                out[p.stem] = {r["symbol"]: r for r in csv.DictReader(h)}
        except OSError:
            continue
    return out


def build() -> list[dict]:
    D = load()
    days = sorted(D)
    rows = []
    hist: dict[str, list[float]] = {}
    for i, d in enumerate(days[:-1]):
        nxt = D[days[i + 1]]
        rets = {}
        for s, r in D[d].items():
            c0, c1 = _f(r.get("close")), _f((nxt.get(s) or {}).get("close"))
            pc = _f((nxt.get(s) or {}).get("prev_close"))
            if c0 and c1 and pc and abs(pc / c0 - 1) < 0.2:          # skip splits / bonus days
                rets[s] = (c1 / c0 - 1) * 100
        if len(rets) < 100:
            continue
        med = st.median(rets.values())
        for s, r in D[d].items():
            if s not in rets:
                continue
            c, pc, oi, doi = _f(r.get("close")), _f(r.get("prev_close")), _f(r.get("fut_oi")), _f(r.get("fut_oi_chg"))
            dp = _f(r.get("deliv_per"))
            nx = nxt.get(s) or {}
            if not c or not pc or not oi or doi is None:
                continue
            roll = (r.get("fut_expiry") != (nxt.get(s) or {}).get("fut_expiry")) or abs(doi / max(oi - doi, 1) * 100) > 60
            prev_dp = hist.get(s, [])[-20:]
            rel_dp = dp / st.mean(prev_dp) if dp and len(prev_dp) >= 10 and st.mean(prev_dp) > 0 else None
            co, po = _f(r.get("call_oi")), _f(r.get("put_oi"))
            rows.append({"day": d, "symbol": s, "px": (c / pc - 1) * 100, "oi": doi / max(oi - doi, 1) * 100, "roll": roll, "dp": dp, "rel_dp": rel_dp,
                         "pcr": (po / co) if co and po else None, "turn": _f(r.get("turnover_cr")), "next": rets[s] - med})
        for s, r in D[d].items():
            v = _f(r.get("deliv_per"))
            if v:
                hist.setdefault(s, []).append(v)
    byday = {}
    for r in rows:
        if r["pcr"] is not None:
            byday.setdefault(r["day"], []).append(r["pcr"])
    cut = {d: (sorted(v)[len(v) // 10], sorted(v)[len(v) * 9 // 10]) for d, v in byday.items() if len(v) >= 50}
    for r in rows:
        lo, hi = cut.get(r["day"], (None, None))
        r["pcr_low"] = bool(r["pcr"] is not None and lo is not None and r["pcr"] <= lo)
        r["pcr_high"] = bool(r["pcr"] is not None and hi is not None and r["pcr"] >= hi)
    return rows


def test(name: str, R: list[dict], pick, direction) -> str:
    g = [(r["day"], direction(r) * r["next"]) for r in R if not r["roll"] and pick(r)]
    if len(g) < 100:
        return f"- {name}: only {len(g)} cases"
    days = sorted({d for d, _ in g})
    per = {}
    for d, v in g:
        per.setdefault(d, []).append(v)
    dm = [st.mean(v) for v in per.values()]
    t = st.mean(dm) / (st.pstdev(dm) / len(dm) ** 0.5) if len(dm) > 2 and st.pstdev(dm) > 0 else 0.0
    mid = days[len(days) // 2]
    a = [v for d, v in g if d < mid]
    b = [v for d, v in g if d >= mid]
    return (f"- {name}: n={len(g)} on {len(days)} days, next-day move vs the market {st.mean(v for _, v in g):+.3f}% right way {100 * sum(v > 0 for _, v in g) / len(g):.0f}%, day-level t={t:+.1f} | "
            f"1st half {st.mean(a):+.3f}% (n{len(a)}), 2nd half {st.mean(b):+.3f}% (n{len(b)})")


def run() -> str:
    R = build()
    days = sorted({r["day"] for r in R})
    L = [f"# NSE daily study - {len(R)} stock-days, {len(days)} days ({days[0]} to {days[-1]})", "", "Next-day close-to-close move minus the market median that day, in the rule's predicted direction. Positive = the rule worked.", ""]
    up = lambda r: 1 if r["px"] > 0 else -1
    L.append("## Futures open interest build-up (price move and OI change on day D)")
    L.append(test("long build-up: price up 1%+ and futures OI up 3%+ -> expect more UP", R, lambda r: r["px"] >= 1 and r["oi"] >= 3, lambda r: 1))
    L.append(test("short build-up: price down 1%+ and futures OI up 3%+ -> expect more DOWN", R, lambda r: r["px"] <= -1 and r["oi"] >= 3, lambda r: -1))
    L.append(test("short covering: price up 1%+ and futures OI down 3%+ -> expect more UP", R, lambda r: r["px"] >= 1 and r["oi"] <= -3, lambda r: 1))
    L.append(test("long unwinding: price down 1%+ and futures OI down 3%+ -> expect more DOWN", R, lambda r: r["px"] <= -1 and r["oi"] <= -3, lambda r: -1))
    L.append(test("big build-up either way: |price| 2%+ and futures OI up 8%+ -> continue", R, lambda r: abs(r["px"]) >= 2 and r["oi"] >= 8, up))
    L.append("")
    L.append("## Reversal versions of the same")
    L.append(test("long build-up -> expect next day DOWN (fade)", R, lambda r: r["px"] >= 1 and r["oi"] >= 3, lambda r: -1))
    L.append(test("short build-up -> expect next day UP (fade)", R, lambda r: r["px"] <= -1 and r["oi"] >= 3, lambda r: 1))
    L.append("")
    L.append("## Delivery %")
    L.append(test("price up 1%+ with delivery 1.25x its own 20-day average -> expect more UP", R, lambda r: r["px"] >= 1 and (r["rel_dp"] or 0) >= 1.25, lambda r: 1))
    L.append(test("price down 1%+ with delivery 1.25x its own 20-day average -> expect more DOWN", R, lambda r: r["px"] <= -1 and (r["rel_dp"] or 0) >= 1.25, lambda r: -1))
    L.append(test("price move 1%+ on LOW delivery (under 0.7x its average) -> expect REVERSAL", R, lambda r: abs(r["px"]) >= 1 and r["rel_dp"] is not None and r["rel_dp"] <= 0.7, lambda r: -up(r)))
    L.append(test("price move 2%+ on high delivery (1.25x) and futures OI up 5%+ -> continue", R, lambda r: abs(r["px"]) >= 2 and (r["rel_dp"] or 0) >= 1.25 and r["oi"] >= 5, up))
    L.append("")
    L.append("## Option put / call open interest")
    L.append(test("put/call OI ratio in the top tenth of the day's stocks -> expect UP (crowded puts)", R, lambda r: r["pcr_high"], lambda r: 1))
    L.append(test("put/call OI ratio in the bottom tenth -> expect DOWN (crowded calls)", R, lambda r: r["pcr_low"], lambda r: -1))
    L += ["", "Reading: a rule counts only if both halves are above zero and |t| is 2 or more. About 14 rules were tried, so one or two passing by chance is expected - a pass needs a forward watch before any use. Information only."]
    return "\n".join(L)


def main() -> int:
    text = run()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
