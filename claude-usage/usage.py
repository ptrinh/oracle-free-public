#!/usr/bin/env python3
"""Claude subscription usage for the account logged in to Claude Code on this machine (headless Linux), read from the
endpoint Claude Code itself uses for /usage: GET api.anthropic.com/api/oauth/usage with the login token in
~/.claude/.credentials.json. Costs no quota and sends no prompt; the token is never printed.

NOTE: this endpoint is undocumented and can change without notice. The script fails loudly (exit 2) when it cannot read it.

  usage.py                       one status line per limit (session, weekly, weekly per model)
  usage.py --alert               print only what is worth a notification: each limit crossing 80/90/100% is reported once
                                 until that limit resets. Pipe the output to your notifier from cron (every 30 min is plenty).
  usage.py --fallback FILE       keep an always-on session off an exhausted model: when the limit of USAGE_SCOPE (default
                                 "fable") is used up, write USAGE_BACKUP (default "opus", an alias that follows the newest version) to FILE; when that limit
                                 has room again, delete FILE. Prints one line when it changes something, so the caller knows
                                 to restart the session (start it with: claude --model "$(head -1 FILE)" when FILE exists).
Exit code 2 = could not read the usage (login expired, endpoint changed, rate-limited with no cached copy)."""
import json, os, sys, time, urllib.request, urllib.error
D = os.path.dirname(os.path.abspath(__file__)); STATE = D + "/state/usage.json"; MARKS = (80, 90, 100)
CACHE = D + "/state/usage-cache.json"; MIN_AGE = 240      # the endpoint answers 429 when polled often: reuse a result under 4 minutes old
def fetch():
    """One cached response on disk shared by every caller; no request while it is fresh; after a 429 no request until Retry-After has passed (default 5 minutes)."""
    now = time.time()
    try: cache = json.load(open(CACHE))
    except Exception: cache = {}
    body = cache.get("body"); age = now - cache.get("savedAt", 0)
    if body and age < MIN_AGE: return body
    if cache.get("retryUntil", 0) > now:
        if body and age < 3600: return body
        raise RuntimeError("429-wait")
    c = json.load(open(os.path.expanduser("~/.claude/.credentials.json")))["claudeAiOauth"]
    r = urllib.request.Request("https://api.anthropic.com/api/oauth/usage", headers={
        "Authorization": "Bearer " + c["accessToken"], "anthropic-beta": "oauth-2025-04-20", "User-Agent": "claude-usage-check/1"})
    try:
        d = json.load(urllib.request.urlopen(r, timeout=12))
    except urllib.error.HTTPError as e:
        if e.code == 429:
            try: wait = int(e.headers.get("Retry-After") or 300)
            except ValueError: wait = 300
            cache["retryUntil"] = now + max(60, wait); _save(cache)
            if body and age < 3600: return body
        raise
    _save({"savedAt": now, "body": d}); return d
def _save(c):
    os.makedirs(D + "/state", exist_ok=True); tmp = CACHE + ".tmp"
    json.dump(c, open(tmp, "w")); os.chmod(tmp, 0o600); os.replace(tmp, CACHE)
def limits(d):
    out = []
    for l in d.get("limits") or []:
        model = (((l.get("scope") or {}).get("model") or {}).get("display_name")) or ""
        name = {"session": "5-hour session", "weekly_all": "weekly (all models)"}.get(l.get("kind"), "weekly, %s only" % model if model else str(l.get("kind")))
        key = "%s:%s" % (l.get("kind"), l.get("scope_key") or model or "")
        out.append((key, name, float(l.get("percent_precise", l.get("percent") or 0)), l.get("resets_at") or ""))
    if not out:                                   # older response shape without "limits"
        for k, name in (("five_hour", "5-hour session"), ("seven_day", "weekly (all models)")):
            if isinstance(d.get(k), dict) and d[k].get("utilization") is not None:
                out.append((k, name, float(d[k].get("utilization_precise", d[k]["utilization"])), d[k].get("resets_at") or ""))
    return out
def when(iso):
    try:
        t = time.mktime(time.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone   # iso is UTC
        return time.strftime("%a %H:%M", time.localtime(t))
    except Exception: return "?"
SCOPE = os.environ.get("USAGE_SCOPE", "fable").lower(); BACKUP = os.environ.get("USAGE_BACKUP", "opus"); MODEL_FILE = ""
def fallback():
    """Limit of the preferred model used up -> write the backup model to MODEL_FILE; room again -> delete the file.
    Prints one line when something changed (the caller restarts the session), nothing when it stays as it is."""
    try: cur = open(MODEL_FILE).read().split("\n")
    except OSError: cur = []
    on_backup = bool(cur) and cur[0].strip() == BACKUP
    try: ls = limits(fetch())
    except Exception: return 2                     # cannot read: keep the current model, do not guess
    fab = [x for x in ls if x[0].startswith("weekly_scoped") and SCOPE in x[0].lower()]
    if fab and fab[0][2] >= 99.5 and not on_backup:
        open(MODEL_FILE, "w").write("%s\n%s\n" % (BACKUP, fab[0][3]))
        print("🔁 The %s limit is used up: switching to %s until it resets (%s). The session restarts, so the conversation in progress is lost." % (SCOPE, BACKUP, when(fab[0][3])))
    elif on_backup:
        reset_passed = False
        if len(cur) > 1 and cur[1].strip():
            try: reset_passed = time.time() > time.mktime(time.strptime(cur[1].strip()[:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone + 120
            except Exception: pass
        if (fab and fab[0][2] < 95) or (not fab and reset_passed):
            os.remove(MODEL_FILE)
            print("🔁 The %s limit has room again (%s): switching back." % (SCOPE, "%.0f%% used" % fab[0][2] if fab else "past its reset time"))
    return 0
def main():
    if "--fallback" in sys.argv:
        global MODEL_FILE
        try: MODEL_FILE = sys.argv[sys.argv.index("--fallback") + 1]
        except IndexError: print("usage: usage.py --fallback FILE"); return 1
        return fallback()
    try: ls = limits(fetch())
    except Exception as e: print("could not read Claude usage (%s %s)" % (type(e).__name__, getattr(e, "code", ""))); return 2
    if not ls: print("could not read Claude usage (the response has no figures)"); return 2
    if "--alert" not in sys.argv:
        for key, name, pct, rs in ls: print("%s: %.0f%% used (resets %s)" % (name, pct, when(rs)))
        return 0
    try: st = json.load(open(STATE))
    except Exception: st = {}
    for key, name, pct, rs in ls:
        prev = st.get(key) or {}
        if prev.get("resets_at") != rs: prev = {"resets_at": rs, "mark": 0}          # new period -> start reporting again
        hit = max([m for m in MARKS if pct >= (99.5 if m == 100 else m - 0.05)] or [0])   # 99.5+ counts as used up, same as --fallback
        if hit < prev.get("mark", 0) and pct < prev["mark"] - 10: prev["mark"] = hit   # limit raised or reset mid-period -> report again on the next crossing
        if hit > prev.get("mark", 0):
            icon = "🔴" if hit >= 100 else "🟠" if hit >= 90 else "🟡"
            tail = "USED UP — agents on this limit will stop answering" if hit >= 100 else "%.0f%% used" % pct
            print("%s Claude usage, %s: %s. Resets %s." % (icon, name, tail, when(rs)))
            prev["mark"] = hit
        st[key] = prev
    os.makedirs(D + "/state", exist_ok=True); json.dump(st, open(STATE, "w"))
    return 0
if __name__ == "__main__": sys.exit(main())
