#!/usr/bin/env python3
"""win-desk-mcp — MCP server (Streamable HTTP, stateless) that lets Claude see and control
a Windows 11 VM on a Proxmox host through a dedicated RDP session of the user `agent`.
The RDP session runs with xfreerdp3 on a virtual Xvfb display (:50) inside the desktop container; input goes through xdotool on that display.
With Windows "Enterprise multi-session", this session does not kick other users' sessions.
Listens on 0.0.0.0, path /mcp. Authentication (Bearer token) is handled by the Caddy gateway in front.
RDP password: ~/mcp/win-rdp.pass; Proxmox token (only VM.PowerMgmt + VM.Audit on /vms/<vmid>): ~/mcp/win-pve.token.

Configuration (environment variables and their defaults):
  WIN_MCP_PORT          8934                      port this server listens on
  WIN_DISPLAY           :50                       X display (Xvfb) that hosts the RDP session
  WIN_RDP_HOST          pve.example.ts.net:13389  host:port of the Windows VM's RDP endpoint
  WIN_XFREERDP          xfreerdp3                 xfreerdp binary (or symlink) to launch
  WIN_MACHINE_NAME      Windows 11 (trimmed nano11 25H2 Pro build, cannot be updated)   description used in the instructions
  WIN_PVE_API           https://pve.example.ts.net:8006/api2/json/nodes/pve/qemu/101   Proxmox API base URL of the VM
  WIN_RESTORE_SNAPSHOT  nano_base                 the only snapshot `restore` may roll back to
  WIN_SERVER_NAME       win-desktop               MCP server name reported to clients
Fixed paths: ~/mcp/win-rdp.pass, ~/mcp/win-pve.token, ~/mcp/win-rdp.log (xfreerdp log).
"""
import base64, json, os, re, signal, ssl, subprocess, time, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("WIN_MCP_PORT", "8934"))
DISPLAY = os.environ.get("WIN_DISPLAY", ":50")
W, H = 1280, 720
RDP_HOST = os.environ.get("WIN_RDP_HOST", "pve.example.ts.net:13389")   # socat on the Proxmox host → Windows VM:3389
XFREERDP = os.environ.get("WIN_XFREERDP", "xfreerdp3")   # each server instance uses its own name (symlink) so pgrep does not mix up their sessions
MACHINE = os.environ.get("WIN_MACHINE_NAME", "Windows 11 (trimmed nano11 25H2 Pro build, cannot be updated)")
PASS_FILE = os.path.expanduser("~/mcp/win-rdp.pass")
PVE_API = os.environ.get("WIN_PVE_API", "https://pve.example.ts.net:8006/api2/json/nodes/pve/qemu/101")
PVE_TOKEN_FILE = os.path.expanduser("~/mcp/win-pve.token")
RESTORE_SNAPSHOT = os.environ.get("WIN_RESTORE_SNAPSHOT", "nano_base")   # the only snapshot restore is allowed to roll back to
INSTRUCTIONS = (
    f"Controls {MACHINE} on a Proxmox host through a dedicated RDP session of the user `agent` (no admin rights), 1280x720 screen. "
    "Workflow: screenshot → look at the image → one action → screenshot again. Coordinates are those of the screenshot image. "
    "Keys: ctrl, alt, shift, super (the Windows key), e.g. super, ctrl+c, alt+F4, Return. `type` also handles non-ASCII text. "
    "The machine may be off or the RDP session not open yet: use power (status/on), then connect. "
    "This Windows machine may be shared with other users: work only in the agent's session, do not touch other users' data, "
    "do not enter passwords, OTP codes or payment details, do not install Windows updates.")

def env():
    e = dict(os.environ); e["DISPLAY"] = DISPLAY; e.pop("WAYLAND_DISPLAY", None); return e

def text(s): return [{"type": "text", "text": s}]

def run(args, timeout=20):
    r = subprocess.run(args, capture_output=True, text=True, timeout=timeout, env=env())
    if r.returncode != 0: raise RuntimeError((r.stderr or r.stdout or f"error {r.returncode}").strip()[:500])
    return r.stdout.strip()

def pgrep(pat):
    return subprocess.run(["pgrep", "-u", str(os.getuid()), "-f", pat], capture_output=True, text=True).stdout.split()

def ensure_xvfb():
    if not pgrep(f"^Xvfb {DISPLAY}( |$)"):
        subprocess.Popen(["Xvfb", DISPLAY, "-screen", "0", f"{W}x{H}x24", "-nolisten", "tcp"], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
        time.sleep(1.5)

def rdp_running(): return bool(pgrep(f"^{re.escape(XFREERDP)} /args-from:stdin"))

def connect(force=False):
    ensure_xvfb()
    if force:
        for p in pgrep(f"^{re.escape(XFREERDP)} /args-from:stdin"): os.kill(int(p), signal.SIGTERM)
        time.sleep(1.5)
    if rdp_running(): return "RDP session already open"
    try: pw = open(PASS_FILE).read().strip()
    except OSError: raise RuntimeError("RDP password file missing")
    args = ["xfreerdp3", f"/v:{RDP_HOST}", "/u:agent", "/cert:ignore", f"/size:{W}x{H}", "/bpp:24", "/network:lan", "/gdi:sw", "-gfx", "/kbd:unicode:on",
            "-wallpaper", "-themes", "+auto-reconnect", "/auto-reconnect-max-retries:10", "/log-level:ERROR", f"/p:{pw}"]
    log = open(os.path.expanduser("~/mcp/win-rdp.log"), "ab")
    # /args-from:stdin must be the only argument: pass every argument (including the password) via stdin so the password never shows in ps.
    p = subprocess.Popen([XFREERDP, "/args-from:stdin"], stdin=subprocess.PIPE, stdout=log, stderr=log, env=env(), start_new_session=True)
    p.stdin.write(("\n".join(args[1:]) + "\n").encode()); p.stdin.close()
    for _ in range(20):
        time.sleep(1)
        if p.poll() is not None: raise RuntimeError(f"xfreerdp3 exited (code {p.returncode}); is the Windows machine on? see ~/mcp/win-rdp.log")
        if subprocess.run(["xdotool", "search", "--name", "FreeRDP"], capture_output=True, env=env()).returncode == 0: break
    time.sleep(3)
    return "RDP session opened; wait a few seconds, then screenshot (the first time, Windows creating the agent's profile can take 1–2 minutes)"

def need_rdp():
    if not rdp_running(): raise RuntimeError("RDP session not open: call connect (if the machine is off, power on first)")

# ---------- Screen actions ----------
def t_screenshot(a):
    need_rdp()
    import tempfile, gi; gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf
    with tempfile.TemporaryDirectory() as d:
        png = os.path.join(d, "s.png")
        subprocess.run(["xfce4-screenshooter", "-f", "-s", png], capture_output=True, timeout=20, env=env())
        if not os.path.exists(png): raise RuntimeError("could not capture display :50")
        ok, buf = GdkPixbuf.Pixbuf.new_from_file(png).save_to_bufferv("jpeg", ["quality"], ["82"])
    return [{"type": "image", "data": base64.b64encode(buf).decode(), "mimeType": "image/jpeg"}] + text(f"Image {W}x{H}.")

def xy(a, kx="x", ky="y"):
    return str(min(W - 1, max(0, round(float(a[kx]))))), str(min(H - 1, max(0, round(float(a[ky])))))

BTN = {"left": "1", "middle": "2", "right": "3"}
def t_click(a):
    need_rdp(); rep = ["--repeat", "2", "--delay", "120"] if a.get("double") else []
    run(["xdotool", "mousemove", *xy(a), "click"] + rep + [BTN.get(a.get("button", "left"), "1")]); return text("clicked")
def t_move(a): need_rdp(); run(["xdotool", "mousemove", *xy(a)]); return text("pointer moved")
def t_drag(a):
    need_rdp(); run(["xdotool", "mousemove", *xy(a, "x1", "y1"), "mousedown", "1", "sleep", "0.2", "mousemove", *xy(a, "x2", "y2"), "sleep", "0.2", "mouseup", "1"])
    return text("dragged")
def t_scroll(a):
    need_rdp()
    if "x" in a and "y" in a: run(["xdotool", "mousemove", *xy(a)])
    n = str(min(30, max(1, int(a.get("amount", 3)))))
    run(["xdotool", "click", "--repeat", n, "4" if a.get("direction") == "up" else "5"]); return text("scrolled")
def t_type(a):
    need_rdp(); s = str(a["text"])
    if all(ord(c) < 128 for c in s):
        run(["xdotool", "type", "--delay", "30", "--", s], timeout=120); return text("typed")
    # Non-ASCII characters cannot go through the RDP keyboard: put them on the clipboard of display :50, then Ctrl+V
    # (FreeRDP syncs the clipboard to Windows).
    for p in pgrep("^xclip -selection clipboard"): os.kill(int(p), signal.SIGTERM)   # drop the old clipboard content
    c = subprocess.Popen(["xclip", "-selection", "clipboard"], stdin=subprocess.PIPE, env=env(),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    c.stdin.write(s.encode()); c.stdin.close()            # xclip stays around to serve the clipboard until the next paste
    time.sleep(0.6); run(["xdotool", "key", "ctrl+v"]); time.sleep(0.3)
    return text("text pasted (via clipboard)")
def t_key(a):
    need_rdp(); keys = str(a["keys"]).split()
    if not keys or not all(re.fullmatch(r"[A-Za-z0-9_+]+", k) for k in keys): raise RuntimeError("invalid keys (e.g. super, ctrl+c, alt+F4, Return)")
    run(["xdotool", "key", "--"] + keys); return text("keys pressed")
def t_connect(a): return text(connect(force=bool(a.get("reconnect"))))

# ---------- VM power control through the Proxmox API ----------
def pve(path, method="GET"):
    try: tok = open(PVE_TOKEN_FILE).read().strip()
    except OSError: raise RuntimeError("Proxmox token file missing")
    ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE   # self-signed certificate; the route stays inside the tailnet
    req = urllib.request.Request(PVE_API + path, method=method, data=b"" if method == "POST" else None,
                                 headers={"Authorization": "PVEAPIToken=" + tok})
    try: return json.load(urllib.request.urlopen(req, timeout=20, context=ctx)).get("data")
    except urllib.error.HTTPError as e: raise RuntimeError(f"Proxmox returned {e.code}: {e.reason}")
    except OSError as e: raise RuntimeError(f"cannot reach Proxmox: {e}")
def vm_state():
    d = pve("/status/current"); return d.get("qmpstatus") or d.get("status"), d
def wait_state(want, secs):
    end = time.time() + secs
    while time.time() < end:
        if vm_state()[0] == want: return True
        time.sleep(3)
    return False
def t_power(a):
    act = a.get("action", "status"); st, d = vm_state()
    if act == "status":
        return text(f"Windows 11: {st}" + (f", up for {int(d.get('uptime', 0)) // 60} min" if st == "running" else "")
                    + f"; agent's RDP session: {'open' if rdp_running() else 'not open'}")
    if d.get("lock"): raise RuntimeError(f"the VM is locked ({d['lock']}), try again later")
    if act == "on":
        if st == "running": return text("already on")
        pve("/status/start", "POST")
        return text("powered on; wait about 1–2 minutes, then call connect" if wait_state("running", 40) else "start command sent but the VM is not running yet")
    if act == "off":
        if st == "stopped": return text("already off")
        pve("/status/shutdown", "POST")                      # guest agent + ACPI: Windows shuts down normally
        return text("shut down" if wait_state("stopped", 180) else "shutdown command sent but the VM is still on (another user may have unsaved work); try again or use force_off")
    if act == "force_off":
        if st == "stopped": return text("already off")
        pve("/status/stop", "POST")
        return text("power cut" if wait_state("stopped", 40) else "power-cut command sent but the VM is still on")
    if act == "restore":
        # Roll the WHOLE Windows machine back to the base snapshot: every change by EVERY user since it was taken is lost. This is a deliberate design choice.
        for p in pgrep(f"^{re.escape(XFREERDP)} /args-from:stdin"): os.kill(int(p), signal.SIGTERM)
        if st != "stopped":
            pve("/status/stop", "POST")
            if not wait_state("stopped", 60): raise RuntimeError("could not stop the VM before restore")
        pve(f"/snapshot/{RESTORE_SNAPSHOT}/rollback", "POST")
        end = time.time() + 300
        while time.time() < end:
            time.sleep(3)
            if not vm_state()[1].get("lock"): break
        else: raise RuntimeError("rollback not finished after 5 minutes")
        if vm_state()[0] != "running": pve("/status/start", "POST")
        ok = wait_state("running", 60)
        return text(f"rolled Windows back to snapshot {RESTORE_SNAPSHOT} and powered on; wait about 2 minutes, then call connect" if ok
                    else f"rolled back to snapshot {RESTORE_SNAPSHOT} but the VM is not running yet; call power on")
    raise RuntimeError("action must be status, on, off, force_off or restore")

XY = {"x": {"type": "number"}, "y": {"type": "number"}}
def schema(props, req=()): return {"type": "object", "properties": props, "required": list(req)}
TOOLS = [
 ("connect", "Open (or reopen, reconnect=true) the agent's RDP session to Windows. Call it before screenshot if the session is not open.", schema({"reconnect": {"type": "boolean"}}), t_connect),
 ("screenshot", "Take a screenshot of the Windows session. Always call it before clicking to get coordinates.", schema({}), t_screenshot),
 ("click", "Click at the given coordinates (from the screenshot).", schema({**XY, "button": {"type": "string", "enum": ["left", "middle", "right"]}, "double": {"type": "boolean"}}, ["x", "y"]), t_click),
 ("move", "Move the pointer to the given coordinates.", schema(XY, ["x", "y"]), t_move),
 ("drag", "Drag with the left button from (x1,y1) to (x2,y2).", schema({k: {"type": "number"} for k in ("x1", "y1", "x2", "y2")}, ["x1", "y1", "x2", "y2"]), t_drag),
 ("scroll", "Scroll up/down, optionally at the given coordinates.", schema({"direction": {"type": "string", "enum": ["up", "down"]}, "amount": {"type": "integer"}, **XY}, ["direction"]), t_scroll),
 ("type", "Type text (non-ASCII included) into the focused window. Not for passwords, OTP codes or payment details.", schema({"text": {"type": "string"}}, ["text"]), t_type),
 ("key", "Press keys or key combinations in xdotool syntax, separated by spaces (e.g. super, ctrl+c, alt+F4, Return).", schema({"keys": {"type": "string"}}, ["keys"]), t_key),
 ("power", "Check the state of the Windows VM or power it on/off. status: check; on: start; off: normal shutdown; force_off: cut power (only when off does not work). "
           "The machine may be shared: shut it down only when you are sure nobody else is using it. "
           "restore: roll the WHOLE machine back to the base snapshot and start it again — ERASES every change by every user since the snapshot was taken; use only when assigned a testing task and the machine must be returned clean.",
  schema({"action": {"type": "string", "enum": ["status", "on", "off", "force_off", "restore"]}}, ["action"]), t_power),
]
BY = {n: fn for n, _, _, fn in TOOLS}

def handle(m):
    mid, method, p = m.get("id"), m.get("method"), m.get("params") or {}
    if mid is None: return None
    ok = lambda r: {"jsonrpc": "2.0", "id": mid, "result": r}
    if method == "initialize":
        return ok({"protocolVersion": p.get("protocolVersion", "2025-03-26"), "capabilities": {"tools": {}},
                   "serverInfo": {"name": os.environ.get("WIN_SERVER_NAME", "win-desktop"), "version": "1.1.0"}, "instructions": INSTRUCTIONS})
    if method == "ping": return ok({})
    if method == "tools/list":
        return ok({"tools": [{"name": n, "description": d, "inputSchema": s} for n, d, s, _ in TOOLS]})
    if method == "tools/call":
        fn = BY.get(p.get("name"))
        if not fn: return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": "no such tool"}}
        try: return ok({"content": fn(p.get("arguments") or {})})
        except Exception as e: return ok({"content": text(f"Error: {e}"), "isError": True})
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "method not found"}}

class Hd(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def send(self, code, body=b"", ctype="application/json"):
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        if self.path == "/health": return self.send(200, b"ok", "text/plain")
        self.send(405)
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
    ThreadingHTTPServer(("0.0.0.0", PORT), Hd).serve_forever()
