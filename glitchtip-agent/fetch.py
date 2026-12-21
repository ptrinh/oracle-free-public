#!/usr/bin/env python3
"""Fetch unresolved issues from GlitchTip (Sentry-compatible API), pick the ones worth a look this week and write a
condensed issues.json. The API token is read from glitchtip.token (mode 600) and never printed. Prints one summary line.
  fetch.py              select issues          fetch.py ignore <id>   mark one issue as ignored"""
import json, os, sys, time, urllib.request, urllib.parse
D = os.path.dirname(os.path.abspath(__file__))
BASE = os.environ.get("GLITCHTIP_URL", "").rstrip("/"); ORG = os.environ.get("GLITCHTIP_ORG", ""); API = BASE + "/api/0"
MAX = int(os.environ.get("GT_MAX", "5")); DAYS = int(os.environ.get("GT_DAYS", "7")); RETRY_DAYS = 28
try: TOKEN = open(D + "/glitchtip.token").read().strip()
except OSError: print("FETCH_ERROR glitchtip.token is missing (GlitchTip > Profile > Auth Tokens; chmod 600)"); sys.exit(1)
def get(path):
    r = urllib.request.Request(API + path, headers={"Authorization": "Bearer " + TOKEN, "User-Agent": "glitchtip-agent/1 (curl-compatible)", "Accept": "application/json"})   # the default urllib User-Agent may be rejected
    return json.load(urllib.request.urlopen(r, timeout=40))
def ts(s):
    try: return time.mktime(time.strptime(s[:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone
    except Exception: return 0
def cut(s, n): s = "" if s is None else str(s); return s if len(s) <= n else s[:n] + "…"
def frames(exc):
    fr = ((exc.get("stacktrace") or {}).get("frames") or [])
    app = [f for f in fr if f.get("inApp") or f.get("in_app")] or fr
    out = []
    for f in app[-12:]:
        ctx = f.get("context") or []
        line = next((c[1] for c in ctx if isinstance(c, list) and len(c) > 1 and c[0] == f.get("lineNo")), f.get("contextLine") or "")
        out.append({"file": cut(f.get("filename") or f.get("absPath"), 160), "function": cut(f.get("function"), 80),
                    "line": f.get("lineNo") or f.get("lineno"), "code": cut(line, 200)})
    return out
def condense(i, ev):
    d = {"id": str(i["id"]), "project": i["project"]["slug"], "title": cut(i["title"], 300), "culprit": cut(i.get("culprit"), 200),
         "level": i.get("level"), "count": int(i.get("count") or 0), "firstSeen": i.get("firstSeen"), "lastSeen": i.get("lastSeen"),
         "url": "%s/%s/issues/%s" % (BASE, ORG, i["id"]), "exceptions": [], "breadcrumbs": [], "tags": {}}
    for t in (ev.get("tags") or [])[:40]:
        if t.get("key") in ("release", "environment", "os.name", "os", "runtime", "browser", "device", "transaction", "url", "handled", "mechanism", "dist"):
            d["tags"][t["key"]] = cut(t.get("value"), 120)
    for e in ev.get("entries") or []:
        if e.get("type") == "exception":
            for x in (e.get("data") or {}).get("values") or []:
                d["exceptions"].append({"type": cut(x.get("type"), 120), "value": cut(x.get("value"), 600), "frames": frames(x)})
        elif e.get("type") == "breadcrumbs":
            for b in ((e.get("data") or {}).get("values") or [])[-12:]:
                d["breadcrumbs"].append(cut("%s %s %s" % (b.get("category") or "", b.get("level") or "", b.get("message") or json.dumps(b.get("data") or {})[:200]), 260))
        elif e.get("type") == "message":
            d["message"] = cut((e.get("data") or {}).get("formatted") or (e.get("data") or {}).get("message"), 600)
    return d
def main():
    try: handled = json.load(open(D + "/state/handled.json"))
    except Exception: handled = {}
    projects = json.load(open(D + "/projects.json")); now = time.time()
    issues = get("/organizations/%s/issues/?query=%s&limit=100" % (ORG, urllib.parse.quote("is:unresolved")))
    rank = {"fatal": 0, "error": 1, "warning": 2}
    stats = {"unresolved": len(issues), "noise": 0, "old": 0, "handled": 0, "unmapped": 0}
    cand = []
    for i in issues:
        if i.get("level") not in rank: stats["noise"] += 1; continue          # info/debug events are not errors
        if now - ts(i.get("lastSeen") or "") > DAYS * 86400: stats["old"] += 1; continue
        h = handled.get(str(i["id"]))
        if h and now - h.get("at", 0) < RETRY_DAYS * 86400: stats["handled"] += 1; continue
        cand.append(i)
    cand.sort(key=lambda i: (rank[i["level"]], -int(i.get("count") or 0)))
    out = []
    for i in cand[:MAX]:
        try: ev = get("/issues/%s/events/latest/" % i["id"])
        except Exception as e: ev = {}
        d = condense(i, ev); d["repo"] = projects.get(d["project"])
        if not d["repo"]: stats["unmapped"] += 1
        out.append(d)
    stats["selected"] = len(out); stats["waiting"] = max(0, len(cand) - MAX)
    json.dump({"stats": stats, "issues": out}, open(D + "/issues.json", "w"), ensure_ascii=False, indent=1)
    print(json.dumps(stats))
def ignore(issue_id):
    assert issue_id.isdigit()
    r = urllib.request.Request(API + "/issues/%s/" % issue_id, json.dumps({"status": "ignored"}).encode(), method="PUT",
                               headers={"Authorization": "Bearer " + TOKEN, "User-Agent": "glitchtip-agent/1 (curl-compatible)", "Content-Type": "application/json", "Accept": "application/json"})
    d = json.load(urllib.request.urlopen(r, timeout=40))
    if d.get("status") != "ignored": raise RuntimeError("status=%s" % d.get("status"))
    print("ignored", issue_id)
if __name__ == "__main__":
    if not (BASE.startswith("https://") and ORG): print("FETCH_ERROR set GLITCHTIP_URL and GLITCHTIP_ORG (config.env)"); sys.exit(1)
    try: ignore(sys.argv[2]) if len(sys.argv) == 3 and sys.argv[1] == "ignore" else main()
    except Exception as e: print("FETCH_ERROR %s %s" % (type(e).__name__, getattr(e, "code", ""))); sys.exit(1)
