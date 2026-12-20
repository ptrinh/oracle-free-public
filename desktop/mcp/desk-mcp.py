#!/usr/bin/env python3
"""desk-mcp — MCP server (Streamable HTTP, stateless) that lets Claude see and control
the XFCE desktop of the user running it (user `agent` in the a1-desktop container).
Uses only the standard library + GdkPixbuf (image downscaling). Listens on 0.0.0.0:8932, path /mcp.
Authentication (Bearer token) is done by the Caddy gateway in front, not here."""
import base64, json, os, re, subprocess, sys, tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("DESK_MCP_PORT", "8932"))
MAXW = 1280          # images sent to Claude are at most 1280 px wide; tool coordinates are relative to this image
INSTRUCTIONS = (
    "Controls the Linux desktop screen (XFCE, ARM64) of user `agent` on the Oracle A1 machine. "
    "Workflow: screenshot → look at the image → one action → screenshot again to check. "
    "x,y coordinates are in pixels of the most recent screenshot image. "
    "Do not enter passwords, OTP codes or payment details; do not close windows you did not open. "
    "For browser-only tasks, prefer the browser toolset (a1-browser) if available.")

def session_env():
    """Borrow DISPLAY/XAUTHORITY/DBUS from the open desktop session (same as the `desk` command)."""
    env = dict(os.environ)
    if not env.get("DISPLAY"):
        p = subprocess.run(["pgrep", "-u", str(os.getuid()), "-x", "xfce4-panel"], capture_output=True, text=True).stdout.split()
        if not p: raise RuntimeError("no desktop session is open yet")
        for kv in open(f"/proc/{p[0]}/environ", "rb").read().split(b"\0"):
            k, _, v = kv.decode(errors="replace").partition("=")
            if k in ("DISPLAY", "XAUTHORITY", "DBUS_SESSION_BUS_ADDRESS"): env[k] = v
    return env

def run(args, timeout=20):
    r = subprocess.run(args, capture_output=True, text=True, timeout=timeout, env=session_env())
    if r.returncode != 0: raise RuntimeError((r.stderr or r.stdout or f"error {r.returncode}").strip()[:500])
    return r.stdout.strip()

def geometry():
    w, h = map(int, run(["xdotool", "getdisplaygeometry"]).split())
    return w, h, max(1.0, w / MAXW)

def real(x, y):
    w, h, f = geometry()
    return str(min(w - 1, max(0, round(float(x) * f)))), str(min(h - 1, max(0, round(float(y) * f))))

def text(s): return [{"type": "text", "text": s}]

def t_screenshot(a):
    import gi; gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf
    w, h, f = geometry()
    with tempfile.TemporaryDirectory() as d:
        png = os.path.join(d, "s.png"); run(["xfce4-screenshooter", "-f", "-s", png])
        pb = GdkPixbuf.Pixbuf.new_from_file(png)
        if f > 1: pb = pb.scale_simple(round(w / f), round(h / f), GdkPixbuf.InterpType.BILINEAR)
        ok, buf = pb.save_to_bufferv("jpeg", ["quality"], ["80"])
    return [{"type": "image", "data": base64.b64encode(buf).decode(), "mimeType": "image/jpeg"}] + \
        text(f"Image {pb.get_width()}x{pb.get_height()} (real screen {w}x{h}). Use this image's coordinates.")

BTN = {"left": "1", "middle": "2", "right": "3"}
def t_click(a):
    x, y = real(a["x"], a["y"]); b = BTN.get(a.get("button", "left"), "1")
    rep = ["--repeat", "2", "--delay", "120"] if a.get("double") else []
    run(["xdotool", "mousemove", x, y, "click"] + rep + [b]); return text("clicked")
def t_move(a):
    run(["xdotool", "mousemove", *real(a["x"], a["y"])]); return text("moved")
def t_drag(a):
    run(["xdotool", "mousemove", *real(a["x1"], a["y1"]), "mousedown", "1", "mousemove", *real(a["x2"], a["y2"]), "mouseup", "1"]); return text("dragged")
def t_scroll(a):
    if "x" in a and "y" in a: run(["xdotool", "mousemove", *real(a["x"], a["y"])])
    n = str(min(30, max(1, int(a.get("amount", 3)))))
    run(["xdotool", "click", "--repeat", n, "4" if a.get("direction") == "up" else "5"]); return text("scrolled")
def t_type(a):
    s = subprocess.run(["fcitx5-remote"], capture_output=True, text=True, env=session_env()).stdout.strip()
    if s == "2": run(["fcitx5-remote", "-c"])      # turn off the Vietnamese input method so it does not turn keystrokes into diacritics
    try: run(["xdotool", "type", "--delay", "25", "--", str(a["text"])], timeout=120)
    finally:
        if s == "2": run(["fcitx5-remote", "-o"])
    return text("typed")
def t_key(a):
    keys = str(a["keys"]).split()
    if not keys or not all(re.fullmatch(r"[A-Za-z0-9_+]+", k) for k in keys): raise RuntimeError("invalid keys (e.g. ctrl+l, Return, alt+F4)")
    run(["xdotool", "key", "--"] + keys); return text("key pressed")
def t_windows(a):
    out = []
    for w in subprocess.run(["xdotool", "search", "--onlyvisible", "--name", ".+"], capture_output=True, text=True, env=session_env()).stdout.split():
        n = subprocess.run(["xdotool", "getwindowname", w], capture_output=True, text=True, env=session_env()).stdout.strip()
        if n: out.append(f"{w}  {n}")
    return text("\n".join(out) or "(no windows)")
def t_focus(a):
    if not re.fullmatch(r"\d+", str(a["id"])): raise RuntimeError("id must be a number")
    run(["xdotool", "windowactivate", "--sync", str(a["id"])]); return text("window focused")
def apps():
    import gi; gi.require_version("Gio", "2.0")
    from gi.repository import Gio
    return {i.get_id(): i for i in Gio.AppInfo.get_all() if i.should_show()}
def t_list_apps(a):
    return text("\n".join(f"{k}  —  {v.get_display_name()}" for k, v in sorted(apps().items())))
def t_launch(a):
    # Only launches installed applications (by .desktop entry), never arbitrary commands.
    app = str(a["app"]); 
    if app not in apps(): raise RuntimeError("no such application; call list_apps to see the names")
    code = ("import gi,sys;gi.require_version('Gio','2.0');from gi.repository import Gio;"
            "Gio.DesktopAppInfo.new(sys.argv[1]).launch([],None)")
    subprocess.Popen([sys.executable, "-c", code, app], env=session_env(), start_new_session=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return text(f"launched {app}")

def t_shell(a):
    """Run a bash command as the user running this server (agent: no sudo, no Docker)."""
    import signal
    cmd = str(a["command"]); tmo = min(600, max(1, int(a.get("timeout_seconds", 60))))
    cwd = os.path.expanduser(str(a.get("cwd") or "~"))
    try: env = session_env()
    except Exception: env = dict(os.environ)                      # commands still run without a desktop session
    p = subprocess.Popen(["bash", "-lc", cmd], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
    try: out, _ = p.communicate(timeout=tmo); note = f"[exit {p.returncode}]"
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL); out, _ = p.communicate(); note = f"[exceeded {tmo} seconds, killed]"
    s = out.decode(errors="replace"); LIM = 30000
    if len(s) > LIM: s = f"[… first {len(s) - LIM} characters dropped]\n" + s[-LIM:]
    return text(s + ("" if s.endswith("\n") or not s else "\n") + note)

def t_restore(a):
    """Reset the agent's desktop to the baseline (/opt/agent-baseline, created by agent-restore/capture.sh on the A1 host)."""
    args = ["python3", "/opt/agent-baseline/restore.py"] + (["--dry-run"] if a.get("dry_run") else [])
    r = subprocess.run(args, capture_output=True, text=True, timeout=300)
    out = (r.stdout + r.stderr).strip()
    if r.returncode != 0: raise RuntimeError(out[-3000:] or f"error {r.returncode}")
    return text(out[-20000:])

XY = {"x": {"type": "number"}, "y": {"type": "number"}}
def schema(props, req=()): return {"type": "object", "properties": props, "required": list(req)}
TOOLS = [
 ("screenshot", "Take a screenshot of the desktop. Always call this before clicking to get coordinates.", schema({}), t_screenshot),
 ("click", "Click the mouse at the coordinates (relative to the screenshot image).", schema({**XY, "button": {"type": "string", "enum": ["left", "middle", "right"]}, "double": {"type": "boolean"}}, ["x", "y"]), t_click),
 ("move", "Move the mouse to the coordinates.", schema(XY, ["x", "y"]), t_move),
 ("drag", "Drag with the left mouse button from (x1,y1) to (x2,y2).", schema({k: {"type": "number"} for k in ("x1", "y1", "x2", "y2")}, ["x1", "y1", "x2", "y2"]), t_drag),
 ("scroll", "Scroll up/down, optionally at the coordinates.", schema({"direction": {"type": "string", "enum": ["up", "down"]}, "amount": {"type": "integer"}, **XY}, ["direction"]), t_scroll),
 ("type", "Type text into the focused window. Do not use for passwords, OTPs or payment details.", schema({"text": {"type": "string"}}, ["text"]), t_type),
 ("key", "Press a key or key combination in xdotool style, separated by spaces (e.g. ctrl+l Return).", schema({"keys": {"type": "string"}}, ["keys"]), t_key),
 ("windows", "List the visible windows (id and title).", schema({}), t_windows),
 ("focus", "Focus a window by id from windows.", schema({"id": {"type": "string"}}, ["id"]), t_focus),
 ("list_apps", "List installed applications (names to use with launch).", schema({}), t_list_apps),
 ("shell", "Run a bash command on the desktop as user agent (no sudo, no Docker; Ubuntu 24.04 ARM64). "
           "Returns stdout+stderr and the exit code. Stops after 60 seconds by default (max 600): run longer jobs in tmux and read the result later. "
           "Do not print or send out tokens, cookies or passwords.",
  schema({"command": {"type": "string"}, "timeout_seconds": {"type": "integer"}, "cwd": {"type": "string"}}, ["command"]), t_shell),
 ("restore", "Reset the agent's desktop to the clean baseline: stops experiment processes, deletes files/folders not in the baseline "
             "and restores modified files in home, cleans /tmp, restores the crontab. Keeps the MCP servers, running agents "
             "(the KEEP list in restore.py), ~/.claude, keys and the desktop session. Use after each experiment; "
             "copy out any results you need to keep first. dry_run=true to only see what would change.",
  schema({"dry_run": {"type": "boolean"}}), t_restore),
 ("launch", "Launch an installed application by name from list_apps (e.g. google-chrome.desktop).", schema({"app": {"type": "string"}}, ["app"]), t_launch),
]
BY = {n: fn for n, _, _, fn in TOOLS}

def handle(m):
    mid, method, p = m.get("id"), m.get("method"), m.get("params") or {}
    if mid is None: return None                                   # notification: no reply
    ok = lambda r: {"jsonrpc": "2.0", "id": mid, "result": r}
    if method == "initialize":
        return ok({"protocolVersion": p.get("protocolVersion", "2025-03-26"), "capabilities": {"tools": {}},
                   "serverInfo": {"name": "a1-desktop", "version": "1.2.0"}, "instructions": INSTRUCTIONS})
    if method == "ping": return ok({})
    if method == "tools/list":
        return ok({"tools": [{"name": n, "description": d, "inputSchema": s} for n, d, s, _ in TOOLS]})
    if method == "tools/call":
        fn = BY.get(p.get("name"))
        if not fn: return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": "no such tool"}}
        try: return ok({"content": fn(p.get("arguments") or {})})
        except Exception as e: return ok({"content": text(f"Error: {e}"), "isError": True})
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "method not found"}}

class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def send(self, code, body=b"", ctype="application/json"):
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        if self.path == "/health": return self.send(200, b"ok", "text/plain")
        self.send(405)                                            # no server-initiated SSE stream
    def do_DELETE(self): self.send(405)
    def do_POST(self):
        if self.path.split("?")[0] != "/mcp": return self.send(404)
        try: m = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
        except Exception: return self.send(400, b'{"jsonrpc":"2.0","id":null,"error":{"code":-32700,"message":"parse error"}}')
        if isinstance(m, list):
            out = [r for r in map(handle, m) if r is not None]
            return self.send(200, json.dumps(out).encode()) if out else self.send(202)
        r = handle(m)
        return self.send(200, json.dumps(r).encode()) if r is not None else self.send(202)

if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
