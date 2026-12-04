"""Do the breakout-candidate tests (breakout_candidates.py) separate good breakouts from bad ones? RESEARCH ONLY - run: python breakout_study.py -> data/shadow_rules/breakout_study.md

For every saved day, every stock: the FIRST time (5-minute steps, 09:30-13:00) it is beyond its opening range. Then what the stock did next IN THE BREAKOUT DIRECTION: the move 60 minutes later, the move to 15:15,
and whether it got +0.7% (about what an option needs for +20%) before going -0.7% back. Stock moves only - no option prices, no costs. Results are split by each test and by the first / second half of the days.
"""
from __future__ import annotations

import statistics as st
from pathlib import Path

import breakout_candidates as bc

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "data" / "shadow_rules" / "breakout_study.md"
STEPS = [f"{h:02d}:{m:02d}" for h in range(9, 14) for m in range(0, 60, 5) if "09:30" <= f"{h:02d}:{m:02d}" <= "13:00"]


def events() -> list[dict]:
    base = ROOT / "data" / "chart_history"
    out = []
    for day in sorted(p.name for p in base.iterdir() if (p / "market_watch_1m.csv").exists()):
        data = bc.load_day(day)
        if len(data) < 50:
            continue
        seen: set[str] = set()
        for at in STEPS:
            secs = bc.sector_moves(data, at)
            for sym, d in data.items():
                if sym in seen:
                    continue
                x = bc.evaluate(sym, d, at, secs)
                if not x:
                    continue
                seen.add(sym)
                sgn = 1 if x["side"] == "BULLISH" else -1
                rows = d["rows"]
                px = x["price"]
                t60 = [r for r in rows if bc._mins(r[0]) >= bc._mins(x["time"]) + 60]
                end = [r for r in rows if r[0] <= "15:15"]
                after = [r for r in rows if r[0] > x["time"]]
                if not t60 or not end or not after:
                    continue
                hit = None
                for r in after:
                    mv = sgn * (r[1] / px - 1) * 100
                    if mv >= 0.7:
                        hit = True
                        break
                    if mv <= -0.7:
                        hit = False
                        break
                out.append({"day": day, **x, "r60": sgn * (t60[0][1] / px - 1) * 100, "rend": sgn * (end[-1][1] / px - 1) * 100, "hit": hit})
    return out


def line(name: str, g: list[dict]) -> str:
    if len(g) < 20:
        return f"- {name}: only {len(g)} events"
    h = [e for e in g if e["hit"] is not None]
    return (f"- {name}: n={len(g)}  avg move +60m {st.mean(e['r60'] for e in g):+.3f}%  to 15:15 {st.mean(e['rend'] for e in g):+.3f}%  "
            f"up at +60m {100 * sum(e['r60'] > 0 for e in g) / len(g):.0f}%  got +0.7% before -0.7%: {100 * sum(e['hit'] for e in h) / max(len(h), 1):.0f}% (of {len(h)})")


def run() -> str:
    E = events()
    days = sorted({e["day"] for e in E})
    mid = days[len(days) // 2]
    L = [f"# Breakout study - {len(E)} first breakouts, {len(days)} days ({days[0]} to {days[-1]}); halves split at {mid}", "", "Moves are the STOCK in the breakout direction after the event (no option prices, no costs).", ""]
    L.append(line("all breakouts", E))
    for name in ("fresh", "not extended", "moving", "wide range", "early", "sector agrees"):
        L += ["", f"## {name}"]
        for lab, ok in (("passes", True), ("fails", False)):
            g = [e for e in E if e["tests"][name] is ok]
            L.append(line(lab, g))
            L.append("    " + line("1st half", [e for e in g if e["day"] < mid]).lstrip("- "))
            L.append("    " + line("2nd half", [e for e in g if e["day"] >= mid]).lstrip("- "))
    L += ["", "## by score (tests passed of 6)"]
    for s in range(7):
        L.append(line(f"score {s}", [e for e in E if e["score"] == s]))
    L += ["", "## the list as built"]
    for lo in (6, 5):
        g = [e for e in E if e["score"] >= lo]
        L += [line(f"score {lo} or more of 6", g), "    " + line("1st half", [e for e in g if e["day"] < mid]).lstrip("- "), "    " + line("2nd half", [e for e in g if e["day"] >= mid]).lstrip("- ")]
    L += ["", "Reading: a test only earns a place if 'passes' beats 'fails' in BOTH halves. The wide-range and early tests were chosen after looking at the same days (in-sample); the two halves agree, but only forward data proves it."]
    return "\n".join(L)


def main() -> int:
    text = run()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
