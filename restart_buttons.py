"""Two small restart buttons on every dashboard page: "Scanner" and "Dashboard" (a control, no trading logic).

A click asks for confirmation, then runs a Windows scheduled task ON DEMAND (schtasks /Run), because the scanner runs elevated and only an elevated task can stop it:

    APlus_Restart_Scanner     restart_scanner_task.ps1    runs the existing restart_scanner_elevated.ps1 (stops exactly one scanner, starts run_intraday_movement.bat; open paper trades are kept)
    APlus_Restart_Dashboard   restart_dashboard_task.ps1  waits 3 s (so the page gets its answer), stops the dashboard on its port, starts it again

The tasks are created once with setup_restart_tasks.ps1 (Administrator PowerShell). Until then the buttons say "not set up". At most one restart per target every 90 seconds. The POST sits behind the
dashboard's own address allow-list and login (aplus_live_pnl_dashboard.py), so it is no more open than the rest of the dashboard.
"""

from __future__ import annotations

import subprocess
import threading
import time
from typing import Any

TASKS = {"scanner": "APlus_Restart_Scanner", "dashboard": "APlus_Restart_Dashboard"}
LABELS = {"scanner": "Scanner", "dashboard": "Dashboard"}
RATE_S = 90.0
_LAST: dict[str, float] = {}
_LOCK = threading.Lock()
_NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _schtasks(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["schtasks", *args], capture_output=True, text=True, timeout=15, creationflags=_NOWIN)


def status() -> dict[str, Any]:
    out = {}
    for key, name in TASKS.items():
        try:
            out[key] = _schtasks("/Query", "/TN", name).returncode == 0
        except Exception:                                   # noqa: BLE001
            out[key] = False
    return {"ok": True, "ready": out}


def trigger(which: str, now: float | None = None) -> dict[str, Any]:
    name = TASKS.get(str(which))
    if not name:
        return {"ok": False, "message": "Unknown target."}
    now = time.time() if now is None else now
    with _LOCK:
        wait = RATE_S - (now - _LAST.get(which, -1e9))
        if wait > 0:
            return {"ok": False, "message": f"{LABELS[which]} was restarted a moment ago. Wait {int(wait) + 1} s."}
        try:
            r = _schtasks("/Run", "/TN", name)
        except Exception as exc:                            # noqa: BLE001
            return {"ok": False, "message": f"Could not start the restart task ({type(exc).__name__})."}
        if r.returncode != 0:
            return {"ok": False, "message": f"{LABELS[which]} restart is not set up yet (task {name} missing). Run setup_restart_tasks.ps1 once as Administrator."}
        _LAST[which] = now
    return {"ok": True, "message": f"{LABELS[which]} restart started." + (" The page will be unavailable for about 10 seconds." if which == "dashboard" else " Takes about 30 seconds; open paper trades are kept.")}


HTML = r"""<div id="aplus-restart" style="position:fixed;right:10px;bottom:10px;z-index:9999;display:flex;gap:6px;align-items:center;font:12px Segoe UI,Arial,sans-serif">
<span id="aplus-restart-msg" style="color:#8ea0bd;max-width:260px"></span>
<button type="button" data-t="scanner" title="Restart the scanner (open paper trades are kept)" style="padding:4px 9px;border-radius:8px;border:1px solid #27334d;background:#121a2d;color:#9db0d2;cursor:pointer;font-weight:700">&#8635; Scanner</button>
<button type="button" data-t="dashboard" title="Restart this dashboard" style="padding:4px 9px;border-radius:8px;border:1px solid #27334d;background:#121a2d;color:#9db0d2;cursor:pointer;font-weight:700">&#8635; Dashboard</button></div>
<script>(function(){var box=document.getElementById("aplus-restart");if(!box)return;var msg=document.getElementById("aplus-restart-msg");
box.onclick=function(e){var b=e.target.closest("button[data-t]");if(!b)return;var t=b.getAttribute("data-t");
if(!confirm(t==="scanner"?"Restart the SCANNER now? Open paper trades are kept; scanning pauses for about 30 seconds.":"Restart the DASHBOARD now? This page will be unavailable for about 10 seconds."))return;
msg.textContent="Working...";fetch("/api/restart",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({which:t})}).then(function(r){return r.json()}).then(function(d){msg.textContent=d.message||"";
if(d.ok&&t==="dashboard")setTimeout(function(){location.reload()},12000)}).catch(function(){msg.textContent=t==="dashboard"?"Restarting...":"Request failed."; if(t==="dashboard")setTimeout(function(){location.reload()},12000)})}})();</script>"""


def inject(html: str) -> str:
    if not isinstance(html, str) or 'id="aplus-restart"' in html or "</body>" not in html:
        return html
    return html.replace("</body>", HTML + "</body>", 1)
