#!/usr/bin/env python3
"""Serves Freebuff's last-seen remaining usage to T3 Code as an HTTP quota source (version 1)."""
import json, os, re, time, datetime
# Freebuff's Standard (free, 1x usage) models; they share one daily pool.
FREE_MODELS = ["DeepSeek V4.1 Flash Efficient", "Beam 1.0", "Nemotron 3.5 Lightning", "Flint 1.0",
               "Glyph Cluster", "Solar Pro 4", "Solar Mini 4"]
from http.server import BaseHTTPRequestHandler, HTTPServer
QUOTA = os.path.join(os.environ.get("FREEBUFF_ACP_HOME") or os.path.expanduser("~/.local/share/freebuff-acp"), "quota.json")
def iso(t): return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).isoformat().replace("+00:00", "Z")
def doc():
    try: q = json.load(open(QUOTA))
    except Exception: q = {}
    w = []
    if q.get("dailyTotalH"):
        used = max(0.0, min(100.0, (1 - q["dailyLeftH"] / q["dailyTotalH"]) * 100))
        win = {"id": "daily", "kind": "other", "label": f"Daily ({q['dailyLeftH']:g}/{q['dailyTotalH']:g} h left)", "usedPercent": round(used, 1)}
        if q.get("resetsAt") and q["resetsAt"] > time.time(): win["resetsAt"] = iso(q["resetsAt"])
        w.append(win)
    if q.get("sessionLeftMin") is not None:
        left = q["sessionLeftMin"]; used = max(0.0, min(100.0, (60 - left) / 60 * 100))
        w.append({"id": "session", "kind": "session", "label": f"Session ({left}m left)", "usedPercent": round(used, 1),
                  "resetsAt": iso(q.get("updatedAt", time.time()) + left * 60)})
    daily = [x for x in w if x["id"] == "daily"]; sess = [x for x in w if x["id"] == "session"]
    accts = []
    for name in FREE_MODELS:
        active = q.get("model") == name
        accts.append({"id": "freebuff-" + re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-"),
                      "label": f"{name} (free)" + (" · in use" if active else ""),
                      "providerInstanceId": "acpLocal_freebuff",
                      "windows": daily + (sess if active else [])})
    return {"version": 1, "accounts": accts}
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        b = json.dumps(doc()).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def log_message(self, *a): pass
HTTPServer(("127.0.0.1", int(os.environ.get("PORT", "47831"))), H).serve_forever()
