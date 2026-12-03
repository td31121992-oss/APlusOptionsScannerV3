"""Does GEX (gex_levels.py) tell us anything on OUR stocks? RESEARCH ONLY - run: python gex_study.py   -> data/shadow_rules/gex_study.md

Every stock-day with a 09:14 chain capture AND the stock's own day path (data/chart_history/<day>/market_watch_1m.csv: open, day high / low, last) is scored against the five claims:

    1  range-bound when gamma is positive   day range / the range the ATM straddle implied, top third of net-gamma score against bottom third (permutation test within days)
    2  walls hold                          the day's high reaches the call wall / the low reaches the put wall LESS often than a strike the same distance away that is NOT a wall
    3  flip level                          stocks above their flip vs below: same range ratio
    4  entering into a wall costs money    paper trades that enter within 0.5% of the opposing wall against all others (permutation test on the trade P&L)
    5  bigger moves when gamma is negative  the same as 1, on the absolute close-to-open move

A test only counts when it beats chance (permutation p < 0.05) - this is the bar a registered forward watch uses too.
"""

from __future__ import annotations

import csv
import random
import statistics as st
from pathlib import Path

import gex_levels as gl

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "data" / "shadow_rules" / "gex_study.md"
rng = random.Random(7)


def day_paths(day: str) -> dict[str, dict[str, float]]:
    path = ROOT / "data" / "chart_history" / day / "market_watch_1m.csv"
    last: dict[str, dict[str, str]] = {}
    try:
        with path.open(encoding="utf-8", newline="") as h:
            for r in csv.DictReader(h):
                last[r["symbol"]] = r
    except OSError:
        return {}
    return {s: {"open": gl._f(r["open_0915"]), "high": gl._f(r["day_high"]), "low": gl._f(r["day_low"]), "last": gl._f(r["ltp"])} for s, r in last.items() if gl._f(r["open_0915"]) > 0}


def rows() -> list[dict]:
    base = ROOT / "data" / "options_intelligence_upstox"
    out = []
    for d in sorted(p.name for p in base.iterdir() if (p / "option_chain_rows.csv.gz").exists()):
        paths = day_paths(d)
        if not paths:
            continue
        for sym, lv in gl.levels(d).items():
            p = paths.get(sym)
            if not p or p["high"] <= 0 or p["low"] <= 0:
                continue
            ls = [(k, "CE", lv["ce_oi"].get(k, 0.0)) for k in lv["strikes"]] + [(k, "PE", lv["pe_oi"].get(k, 0.0)) for k in lv["strikes"]]
            gross = sum(gl.gamma(lv["spot"], k, lv["atm_iv"], lv["t_years"]) * oi for k, _, oi in ls) * lv["spot"] ** 2 * 0.01
            daily_sd = lv["atm_iv"] / (252 ** 0.5)
            rng_pct = (p["high"] - p["low"]) / p["open"]
            out.append({"day": d, "symbol": sym, **lv, **p, "score": lv["net_gex"] / gross if gross > 0 else 0.0, "ratio": rng_pct / daily_sd if daily_sd > 0 else None,
                        "absmove": abs(p["last"] / p["open"] - 1) / daily_sd if daily_sd > 0 else None, "daily_sd": daily_sd})
    return out


def perm_diff(a_vals: list[float], b_vals: list[float], groups_a: list[str], groups_b: list[str], n: int = 4000) -> tuple[float, float]:
    """Mean(a) - mean(b), and the share of within-day label shuffles that give a difference at least as extreme."""
    real = st.mean(a_vals) - st.mean(b_vals)
    vals = [(g, v, 1) for g, v in zip(groups_a, a_vals)] + [(g, v, 0) for g, v in zip(groups_b, b_vals)]
    by: dict[str, list[tuple[float, int]]] = {}
    for g, v, lab in vals:
        by.setdefault(g, []).append((v, lab))
    hit = 0
    for _ in range(n):
        sa, sb = [], []
        for items in by.values():
            labs = [lab for _, lab in items]
            rng.shuffle(labs)
            for (v, _), lab in zip(items, labs):
                (sa if lab else sb).append(v)
        if sa and sb and abs(st.mean(sa) - st.mean(sb)) >= abs(real):
            hit += 1
    return real, hit / n


def run() -> str:
    R = rows()
    lines = [f"# GEX study - {len(R)} stock-days over {len({r['day'] for r in R})} days ({R[0]['day']} to {R[-1]['day']})", ""]
    ok = [r for r in R if r["ratio"] is not None]
    # 1 and 5: top vs bottom third of the net-gamma score, within each day
    top, bot = [], []
    for d in sorted({r['day'] for r in ok}):
        day = sorted((r for r in ok if r["day"] == d), key=lambda r: r["score"])
        k = len(day) // 3
        if k >= 5:
            bot += day[:k]
            top += day[-k:]
    lines.append("## Claims 1 and 5: positive vs negative gamma (top vs bottom third of the net-gamma score, same day)")
    for name, key, meaning in (("day range / implied range", "ratio", "claim 1 says positive gamma -> SMALLER"), ("|close - open| / implied daily sd", "absmove", "claim 5 says negative gamma -> LARGER")):
        d, p = perm_diff([r[key] for r in top], [r[key] for r in bot], [r["day"] for r in top], [r["day"] for r in bot])
        lines.append(f"- {name}: positive-gamma third {st.mean(r[key] for r in top):.2f} vs negative-gamma third {st.mean(r[key] for r in bot):.2f} (difference {d:+.2f}, permutation p={p:.3f}); {meaning}. n={len(top)} / {len(bot)}")
    # 3: flip
    a = [r for r in ok if r["flip"] and r["spot"] > r["flip"]]
    b = [r for r in ok if r["flip"] and r["spot"] < r["flip"]]
    lines += ["", "## Claim 3: spot above vs below the flip level"]
    if len(a) >= 20 and len(b) >= 20:
        d, p = perm_diff([r["ratio"] for r in a], [r["ratio"] for r in b], [r["day"] for r in a], [r["day"] for r in b])
        lines.append(f"- range ratio above flip {st.mean(r['ratio'] for r in a):.2f} (n={len(a)}) vs below {st.mean(r['ratio'] for r in b):.2f} (n={len(b)}): difference {d:+.2f}, p={p:.3f}")
    else:
        lines.append(f"- not enough stock-days on both sides of the flip (above {len(a)}, below {len(b)}).")
    # 2: walls versus equally distant non-wall strikes
    lines += ["", "## Claim 2: do the walls hold? (touch rate of the wall against other strikes the same distance away, in implied-daily-sd units)"]
    for side in ("call", "put"):
        w_hit, c_hit, n = 0, 0.0, 0
        for r in R:
            sd = r["daily_sd"] * r["spot"]
            if sd <= 0:
                continue
            wall = r["call_wall"] if side == "call" else r["put_wall"]
            if (side == "call" and r["call_wall_edge"]) or (side == "put" and r["put_wall_edge"]):
                continue
            dist = abs(wall - r["spot"]) / sd
            cands = [k for k in r["strikes"] if k != wall and ((k >= r["spot"]) if side == "call" else (k <= r["spot"])) and abs(abs(k - r["spot"]) / sd - dist) <= 0.35 * max(dist, 0.3)]
            if not cands:
                continue
            touch = (lambda k: r["high"] >= k) if side == "call" else (lambda k: r["low"] <= k)
            w_hit += touch(wall)
            c_hit += sum(touch(k) for k in cands) / len(cands)
            n += 1
        if n:
            lines.append(f"- {side} wall: touched on {w_hit / n * 100:.1f}% of {n} stock-days; comparable non-wall strikes {c_hit / n * 100:.1f}% (a wall that repels price would be clearly lower)")
    # 4: trades
    lines += ["", "## Claim 4: paper trades entering within 0.5% of the opposing wall"]
    try:
        import exit_scoreboard as e

        T = [t for t in e.load_trades("2020-01-01")]
        mark = [(t, gl.into_wall(t)) for t in T]
        yes = [(t["entry_time"][:10], float(t["net_pnl"])) for t, f in mark if f is True]
        no = [(t["entry_time"][:10], float(t["net_pnl"])) for t, f in mark if f is False]
        if len(yes) >= 15 and len(no) >= 15:
            d, p = perm_diff([v for _, v in yes], [v for _, v in no], [g for g, _ in yes], [g for g, _ in no])
            lines.append(f"- into a wall: {len(yes)} trades, avg Rs {st.mean(v for _, v in yes):+,.0f}, total Rs {sum(v for _, v in yes):+,.0f}; other trades with levels: {len(no)}, avg Rs {st.mean(v for _, v in no):+,.0f}; "
                         f"difference Rs {d:+,.0f} per trade, permutation p={p:.3f}")
        else:
            lines.append(f"- too few trades near a wall ({len(yes)}) to say anything.")
    except Exception as exc:                                  # noqa: BLE001
        lines.append(f"- could not score trades ({type(exc).__name__}).")
    lines += ["", "Reading: only a result with p < 0.05 AND the direction the claim predicts counts. Everything else is noise. Information only; nothing here trades."]
    return "\n".join(lines)


def main() -> int:
    text = run()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
