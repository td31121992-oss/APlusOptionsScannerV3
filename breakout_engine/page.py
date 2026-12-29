"""The /breakout-engine dashboard page: the two records side by side and the latest day's candidates."""

from __future__ import annotations

import html

from breakout_engine import records


def _num(value, unit: str = "%") -> str:
    return "-" if value is None else f"{value:+.2f}{unit}"


def page() -> str:
    rows = records.load()
    head = "".join(
        f"<tr><td>{name}</td><td>{s['candidates']}</td><td>{s['trades']}</td><td>{_num(s['average'])}</td>"
        f"<td>{'-' if s['won'] is None else format(s['won'], '.0f') + '%'}</td><td>{_num(s['without_two_best_days'])}</td><td>{s['days_up']} of {s['days']}</td></tr>"
        for name, s in records.summary(rows).items())
    day = max((r["day"] for r in rows), default="")
    body = "".join("<tr>" + "".join(f"<td>{html.escape(str(r[k]))}</td>" for k in records.FIELDS[1:]) + "</tr>" for r in rows if r["day"] == day)
    return f"""<!doctype html><html><head><meta charset=utf-8><title>Breakout engine</title>
<style>body{{background:#0b1020;color:#e7eefc;font:14px system-ui;margin:14px}}a{{color:#7dd3fc}}table{{border-collapse:collapse;margin-bottom:18px}}td,th{{border:1px solid #27334d;padding:5px 9px}}</style></head>
<body><p><a href="/">&larr; Dashboard</a></p><h2>Breakout engine (paper record only)</h2>
<p>Written after the close. No trade is placed or changed. In the test before this record began, the confirmed rule lost 2.38% per trade.</p>
<table><tr><th>Detector</th><th>Candidates</th><th>Traded</th><th>Average</th><th>Won</th><th>Without 2 best days</th><th>Days up</th></tr>{head}</table>
<h3>{html.escape(day) or 'No day recorded yet'}</h3>
<table><tr>{''.join(f'<th>{k}</th>' for k in records.FIELDS[1:])}</tr>{body}</table></body></html>"""
