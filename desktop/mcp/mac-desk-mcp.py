#!/usr/bin/env python3
"""mac-desk-mcp — MCP server (Streamable HTTP, stateless) that lets Claude see and control the screen
of a macOS VM on a Proxmox host through QEMU's VNC port. Nothing is installed inside macOS.
Standard library only (including DES for VNC authentication and PNG encoding). Listens on 0.0.0.0, path /mcp.
Authentication (Bearer token) is handled by the Caddy gateway in front, not here.

Configuration (environment variables and their defaults):
  MAC_MCP_PORT          8933                 port this server listens on
  MAC_VNC_HOST          pve.example.ts.net   host exposing the VM's QEMU VNC port
  MAC_VNC_PORT          5977                 VNC port
  MAC_VNC_PASS_FILE     ~/mcp/mac-vnc.pass   file holding the VNC password
  MAC_PVE_API           https://pve.example.ts.net:8006/api2/json/nodes/pve/qemu/100   Proxmox API base URL of the VM
  MAC_PVE_TOKEN_FILE    ~/mcp/mac-pve.token  file holding the Proxmox API token
  MAC_RESTORE_SNAPSHOT  mac_base             the only snapshot `restore` may roll back to
"""
import base64, json, os, re, socket, ssl, struct, threading, time, urllib.error, urllib.request, zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("MAC_MCP_PORT", "8933"))
VNC_HOST = os.environ.get("MAC_VNC_HOST", "pve.example.ts.net")
VNC_PORT = int(os.environ.get("MAC_VNC_PORT", "5977"))
PASS_FILE = os.environ.get("MAC_VNC_PASS_FILE", os.path.expanduser("~/mcp/mac-vnc.pass"))
PVE_API = os.environ.get("MAC_PVE_API", "https://pve.example.ts.net:8006/api2/json/nodes/pve/qemu/100")
RESTORE_SNAPSHOT = os.environ.get("MAC_RESTORE_SNAPSHOT", "mac_base")   # the only snapshot restore is allowed to roll back to
PVE_TOKEN_FILE = os.environ.get("MAC_PVE_TOKEN_FILE", os.path.expanduser("~/mcp/mac-pve.token"))   # token has only VM.PowerMgmt + VM.Audit on /vms/<vmid>
INSTRUCTIONS = (
    "Controls the screen of a macOS 15 virtual machine (Hackintosh on a Proxmox host, user `agent`, 1280x720, no GPU so the UI is slow). "
    "Workflow: screenshot → look at the image → one action → wait a beat → screenshot again to check. "
    "x,y coordinates are in pixels of the screenshot image. The Command key is written cmd, Option is alt (e.g. cmd+space, cmd+shift+space opens Spotlight, cmd+q). "
    "The machine may be off: `power` with action=status to check, on to start it (boot takes about 1 minute, logs in automatically), off to shut it down. "
    "`type` can only type ASCII characters. Do not enter passwords, OTP codes or payment details; do not update macOS; do not close windows you did not open.")

# ---------- DES (only to answer the VNC challenge) ----------
_IP = [58,50,42,34,26,18,10,2,60,52,44,36,28,20,12,4,62,54,46,38,30,22,14,6,64,56,48,40,32,24,16,8,
       57,49,41,33,25,17,9,1,59,51,43,35,27,19,11,3,61,53,45,37,29,21,13,5,63,55,47,39,31,23,15,7]
_FP = [40,8,48,16,56,24,64,32,39,7,47,15,55,23,63,31,38,6,46,14,54,22,62,30,37,5,45,13,53,21,61,29,
       36,4,44,12,52,20,60,28,35,3,43,11,51,19,59,27,34,2,42,10,50,18,58,26,33,1,41,9,49,17,57,25]
_E = [32,1,2,3,4,5,4,5,6,7,8,9,8,9,10,11,12,13,12,13,14,15,16,17,16,17,18,19,20,21,20,21,22,23,24,25,24,25,26,27,28,29,28,29,30,31,32,1]
_P = [16,7,20,21,29,12,28,17,1,15,23,26,5,18,31,10,2,8,24,14,32,27,3,9,19,13,30,6,22,11,4,25]
_PC1 = [57,49,41,33,25,17,9,1,58,50,42,34,26,18,10,2,59,51,43,35,27,19,11,3,60,52,44,36,
        63,55,47,39,31,23,15,7,62,54,46,38,30,22,14,6,61,53,45,37,29,21,13,5,28,20,12,4]
_PC2 = [14,17,11,24,1,5,3,28,15,6,21,10,23,19,12,4,26,8,16,7,27,20,13,2,41,52,31,37,47,55,30,40,51,45,33,48,44,49,39,56,34,53,46,42,50,36,29,32]
_SH = [1,1,2,2,2,2,2,2,1,2,2,2,2,2,2,1]
_S = [
 [14,4,13,1,2,15,11,8,3,10,6,12,5,9,0,7,0,15,7,4,14,2,13,1,10,6,12,11,9,5,3,8,4,1,14,8,13,6,2,11,15,12,9,7,3,10,5,0,15,12,8,2,4,9,1,7,5,11,3,14,10,0,6,13],
 [15,1,8,14,6,11,3,4,9,7,2,13,12,0,5,10,3,13,4,7,15,2,8,14,12,0,1,10,6,9,11,5,0,14,7,11,10,4,13,1,5,8,12,6,9,3,2,15,13,8,10,1,3,15,4,2,11,6,7,12,0,5,14,9],
 [10,0,9,14,6,3,15,5,1,13,12,7,11,4,2,8,13,7,0,9,3,4,6,10,2,8,5,14,12,11,15,1,13,6,4,9,8,15,3,0,11,1,2,12,5,10,14,7,1,10,13,0,6,9,8,7,4,15,14,3,11,5,2,12],
 [7,13,14,3,0,6,9,10,1,2,8,5,11,12,4,15,13,8,11,5,6,15,0,3,4,7,2,12,1,10,14,9,10,6,9,0,12,11,7,13,15,1,3,14,5,2,8,4,3,15,0,6,10,1,13,8,9,4,5,11,12,7,2,14],
 [2,12,4,1,7,10,11,6,8,5,3,15,13,0,14,9,14,11,2,12,4,7,13,1,5,0,15,10,3,9,8,6,4,2,1,11,10,13,7,8,15,9,12,5,6,3,0,14,11,8,12,7,1,14,2,13,6,15,0,9,10,4,5,3],
 [12,1,10,15,9,2,6,8,0,13,3,4,14,7,5,11,10,15,4,2,7,12,9,5,6,1,13,14,0,11,3,8,9,14,15,5,2,8,12,3,7,0,4,10,1,13,11,6,4,3,2,12,9,5,15,10,11,14,1,7,6,0,8,13],
 [4,11,2,14,15,0,8,13,3,12,9,7,5,10,6,1,13,0,11,7,4,9,1,10,14,3,5,12,2,15,8,6,1,4,11,13,12,3,7,14,10,15,6,8,0,5,9,2,6,11,13,8,1,4,10,7,9,5,0,15,14,2,3,12],
 [13,2,8,4,6,15,11,1,10,9,3,14,5,0,12,7,1,15,13,8,10,3,7,4,12,5,6,11,0,14,9,2,7,11,4,1,9,12,14,2,0,6,10,13,15,3,5,8,2,1,14,7,4,10,8,13,15,12,9,0,3,5,6,11]]

def _perm(v, table, n):
    r = 0
    for t in table: r = (r << 1) | ((v >> (n - t)) & 1)
    return r

def des_encrypt(key8, block8):
    k = _perm(int.from_bytes(key8, "big"), _PC1, 64)
    c, d = k >> 28, k & 0xFFFFFFF
    subkeys = []
    for s in _SH:
        c = ((c << s) | (c >> (28 - s))) & 0xFFFFFFF
        d = ((d << s) | (d >> (28 - s))) & 0xFFFFFFF
        subkeys.append(_perm((c << 28) | d, _PC2, 56))
    v = _perm(int.from_bytes(block8, "big"), _IP, 64)
    l, r = v >> 32, v & 0xFFFFFFFF
    for sk in subkeys:
        x = _perm(r, _E, 32) ^ sk
        f = 0
        for i in range(8):
            six = (x >> (42 - 6 * i)) & 0x3F
            row, col = ((six >> 4) & 2) | (six & 1), (six >> 1) & 0xF
            f = (f << 4) | _S[i][row * 16 + col]
        l, r = r, l ^ _perm(f, _P, 32)
    return _perm((r << 32) | l, _FP, 64).to_bytes(8, "big")

def vnc_response(password, challenge):
    key = bytes(int(f"{b:08b}"[::-1], 2) for b in password.encode("latin-1")[:8].ljust(8, b"\0"))   # VNC reverses the bits of each key byte
    return des_encrypt(key, challenge[:8]) + des_encrypt(key, challenge[8:16])

# ---------- Minimal RFB (VNC) ----------
class RFB:
    def __init__(self):
        try: self.s = socket.create_connection((VNC_HOST, VNC_PORT), timeout=10)
        except OSError: raise RuntimeError("cannot reach the screen: the VM may be off (call power with action=status / on)")
        self.s.settimeout(20)
        ver = self._rx(12)
        if not ver.startswith(b"RFB "): raise RuntimeError("the other end is not VNC")
        self.s.sendall(b"RFB 003.008\n")
        n = self._rx(1)[0]
        if n == 0: raise RuntimeError("VNC refused: " + self._rx(struct.unpack(">I", self._rx(4))[0]).decode(errors="replace"))
        types = self._rx(n)
        if 2 in types:
            self.s.sendall(b"\x02")
            try: pw = open(PASS_FILE).read().strip()
            except OSError: raise RuntimeError("VNC password file missing")
            self.s.sendall(vnc_response(pw, self._rx(16)))
        elif 1 in types: self.s.sendall(b"\x01")
        else: raise RuntimeError("unsupported VNC authentication type")
        if struct.unpack(">I", self._rx(4))[0] != 0: raise RuntimeError("wrong VNC password")
        self.s.sendall(b"\x01")                                    # shared: do not kick other sessions (Guacamole)
        self.w, self.h = struct.unpack(">HH", self._rx(4)); self._rx(16)
        self._rx(struct.unpack(">I", self._rx(4))[0])
        # 32 bpp, little-endian, in-memory byte order: B G R X; raw encoding only
        self.s.sendall(struct.pack(">BxxxBBBBHHHBBBxxx", 0, 32, 24, 0, 1, 255, 255, 255, 16, 8, 0))
        self.s.sendall(struct.pack(">BxHi", 2, 1, 0))
    def _rx(self, n):
        buf = bytearray()
        while len(buf) < n:
            c = self.s.recv(min(1 << 20, n - len(buf)))
            if not c: raise RuntimeError("VNC closed the connection")
            buf += c
        return bytes(buf)
    def close(self):
        try: self.s.close()
        except OSError: pass
    def frame(self):
        """Return (w, h, RGB bytes)."""
        w, h = self.w, self.h
        self.s.sendall(struct.pack(">BBHHHH", 3, 0, 0, 0, w, h))
        fb = bytearray(w * h * 4); got = 0
        while got < w * h:
            t = self._rx(1)[0]
            if t == 0:
                for _ in range(struct.unpack(">xH", self._rx(3))[0]):
                    x, y, rw, rh, enc = struct.unpack(">HHHHi", self._rx(12))
                    if enc != 0: raise RuntimeError(f"unknown VNC encoding {enc}")
                    data = self._rx(rw * rh * 4)
                    for row in range(rh):
                        o = ((y + row) * w + x) * 4; fb[o:o + rw * 4] = data[row * rw * 4:(row + 1) * rw * 4]
                    got += rw * rh
            elif t == 1: self._rx(1); self._rx(struct.unpack(">HH", self._rx(4))[1] * 6)
            elif t == 2: pass
            elif t == 3: self._rx(3); self._rx(struct.unpack(">I", self._rx(4))[0])
            else: raise RuntimeError(f"unknown VNC message {t}")
        rgb = bytearray(w * h * 3); rgb[0::3] = fb[2::4]; rgb[1::3] = fb[1::4]; rgb[2::3] = fb[0::4]
        return w, h, bytes(rgb)
    def pointer(self, x, y, mask=0):
        x = min(self.w - 1, max(0, round(float(x)))); y = min(self.h - 1, max(0, round(float(y))))
        self.s.sendall(struct.pack(">BBHH", 5, mask, x, y)); time.sleep(0.04)
    def key(self, sym, down):
        self.s.sendall(struct.pack(">BBxxI", 4, 1 if down else 0, sym)); time.sleep(0.03)

LOCK = threading.Lock()
def with_vnc(fn):
    with LOCK:
        r = RFB()
        try: out = fn(r); time.sleep(0.15); return out      # let QEMU take in all events before closing
        finally: r.close()

def png(w, h, rgb):
    def chunk(tag, data): return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    raw = b"".join(b"\0" + rgb[y * w * 3:(y + 1) * w * 3] for y in range(h))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")

def text(s): return [{"type": "text", "text": s}]

def t_screenshot(a):
    w, h, rgb = with_vnc(lambda r: r.frame())
    return [{"type": "image", "data": base64.b64encode(png(w, h, rgb)).decode(), "mimeType": "image/png"}] + \
        text(f"Image {w}x{h}. Use this image's coordinates.")

BTN = {"left": 1, "middle": 2, "right": 4}
def t_click(a):
    b = BTN.get(a.get("button", "left"), 1)
    def go(r):
        r.pointer(a["x"], a["y"])
        for _ in range(2 if a.get("double") else 1):
            r.pointer(a["x"], a["y"], b); r.pointer(a["x"], a["y"]); time.sleep(0.08)
    with_vnc(go); return text("clicked")
def t_move(a):
    with_vnc(lambda r: r.pointer(a["x"], a["y"])); return text("pointer moved")
def t_drag(a):
    def go(r):
        r.pointer(a["x1"], a["y1"]); r.pointer(a["x1"], a["y1"], 1); time.sleep(0.15)
        for i in range(1, 11):
            r.pointer(a["x1"] + (a["x2"] - a["x1"]) * i / 10, a["y1"] + (a["y2"] - a["y1"]) * i / 10, 1)
        time.sleep(0.15); r.pointer(a["x2"], a["y2"])
    with_vnc(go); return text("dragged")
def t_scroll(a):
    n = min(30, max(1, int(a.get("amount", 3)))); m = 8 if a.get("direction") == "up" else 16
    def go(r):
        x, y = a.get("x", r.w // 2), a.get("y", r.h // 2); r.pointer(x, y)
        for _ in range(n): r.pointer(x, y, m); r.pointer(x, y)
    with_vnc(go); return text("scrolled")

SHIFT = 0xFFE1
KEYS = {
    "cmd": 0xFFEB, "command": 0xFFEB, "super": 0xFFEB, "meta": 0xFFEB, "win": 0xFFEB,
    "alt": 0xFFE9, "option": 0xFFE9, "opt": 0xFFE9, "ctrl": 0xFFE3, "control": 0xFFE3, "shift": SHIFT,
    "return": 0xFF0D, "enter": 0xFF0D, "escape": 0xFF1B, "esc": 0xFF1B, "tab": 0xFF09, "backspace": 0xFF08,
    "delete": 0xFFFF, "space": 0x20, "left": 0xFF51, "up": 0xFF52, "right": 0xFF53, "down": 0xFF54,
    "home": 0xFF50, "end": 0xFF57, "page_up": 0xFF55, "pageup": 0xFF55, "page_down": 0xFF56, "pagedown": 0xFF56,
    **{f"f{i}": 0xFFBD + i for i in range(1, 13)}}
def keysym(name):
    if len(name) == 1 and 0x20 <= ord(name) < 0x7F: return ord(name.lower())
    k = KEYS.get(name.lower())
    if k is None: raise RuntimeError(f"unknown key `{name}`")
    return k
def t_key(a):
    combos = str(a["keys"]).split()
    if not combos: raise RuntimeError("missing keys (e.g. cmd+space, Return, cmd+shift+4)")
    parsed = [[keysym(k) for k in (c.split("+") if len(c) > 1 else [c])] for c in combos]
    def go(r):
        for syms in parsed:
            for s in syms: r.key(s, True)
            for s in reversed(syms): r.key(s, False)
            time.sleep(0.08)
    with_vnc(go); return text("keys pressed")
SHIFTED = set('~!@#$%^&*()_+{}|:"<>?')
def t_type(a):
    s = str(a["text"])
    bad = sorted({c for c in s if not (0x20 <= ord(c) < 0x7F or c in "\n\t")})
    if bad: raise RuntimeError("only ASCII characters can be typed; cannot type: " + " ".join(bad[:10]))
    def go(r):
        for c in s:
            if c == "\n": sym, sh = 0xFF0D, False
            elif c == "\t": sym, sh = 0xFF09, False
            else: sym, sh = ord(c), c.isupper() or c in SHIFTED
            if sh: r.key(SHIFT, True)
            r.key(sym, True); r.key(sym, False)
            if sh: r.key(SHIFT, False)
    with_vnc(go); return text("typed")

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
        return text(f"macOS VM: {st}" + (f", up for {int(d.get('uptime', 0)) // 60} min" if st == "running" else "") + (f", locked: {d['lock']}" if d.get("lock") else ""))
    if d.get("lock"): raise RuntimeError(f"the VM is locked ({d['lock']}), try again later")
    if act == "on":
        if st == "running": return text("already on")
        pve("/status/start", "POST")
        return text("powered on; wait about 1 minute, then screenshot" if wait_state("running", 40) else "start command sent but the VM is not running yet")
    if act == "off":
        if st == "stopped": return text("already off")
        # macOS ignores Proxmox's ACPI power button, so shut down through the UI: Apple menu → Shut Down… → Return.
        def go(r):
            if (r.w, r.h) != (1280, 720): raise RuntimeError(f"resolution {r.w}x{r.h} is not 1280x720; shut down by hand through the Apple menu or use force_off")
            r.key(0xFF1B, True); r.key(0xFF1B, False)
            r.pointer(27, 11); r.pointer(27, 11, 1); r.pointer(27, 11); time.sleep(1.2)
            r.pointer(58, 239); time.sleep(0.3); r.pointer(58, 239, 1); r.pointer(58, 239); time.sleep(2.5)
            r.key(0xFF0D, True); r.key(0xFF0D, False)
        with_vnc(go)
        return text("shut down" if wait_state("stopped", 90) else "shutdown command sent but the VM is still on; take a screenshot to check, or use force_off")
    if act == "force_off":
        if st == "stopped": return text("already off")
        pve("/status/stop", "POST")
        return text("power cut" if wait_state("stopped", 40) else "power-cut command sent but the VM is still on")
    if act == "restore":
        # Roll the VM back to the clean snapshot (default mac_base): every change since it was taken is erased, then the VM is started again.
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
        return text(f"rolled back to snapshot {RESTORE_SNAPSHOT} and powered on; wait about 1 minute, then screenshot" if ok else f"rolled back to snapshot {RESTORE_SNAPSHOT} but the VM is not running yet; call power on")
    raise RuntimeError("action must be status, on, off, force_off or restore")

XY = {"x": {"type": "number"}, "y": {"type": "number"}}
def schema(props, req=()): return {"type": "object", "properties": props, "required": list(req)}
TOOLS = [
 ("screenshot", "Take a screenshot of macOS. Always call it before clicking to get coordinates.", schema({}), t_screenshot),
 ("click", "Click at the given coordinates (from the screenshot).", schema({**XY, "button": {"type": "string", "enum": ["left", "middle", "right"]}, "double": {"type": "boolean"}}, ["x", "y"]), t_click),
 ("move", "Move the pointer to the given coordinates.", schema(XY, ["x", "y"]), t_move),
 ("drag", "Drag with the left button from (x1,y1) to (x2,y2).", schema({k: {"type": "number"} for k in ("x1", "y1", "x2", "y2")}, ["x1", "y1", "x2", "y2"]), t_drag),
 ("scroll", "Scroll up/down, optionally at the given coordinates.", schema({"direction": {"type": "string", "enum": ["up", "down"]}, "amount": {"type": "integer"}, **XY}, ["direction"]), t_scroll),
 ("type", "Type ASCII text into the focused window. Not for passwords, OTP codes or payment details.", schema({"text": {"type": "string"}}, ["text"]), t_type),
 ("power", "Check the state of the macOS VM or power it on/off. status: check; on: start; off: normal shutdown; force_off: cut power (only when off does not work; unsaved data may be lost); "
           "restore: roll the VM back to the clean snapshot (minimal macOS + Command Line Tools, no Xcode) and start it again, ERASING every change since the snapshot was taken. Use after each test; copy out any results you need first.",
  schema({"action": {"type": "string", "enum": ["status", "on", "off", "force_off", "restore"]}}, ["action"]), t_power),
 ("key", "Press keys or key combinations, separated by spaces (e.g. cmd+space Return, cmd+shift+space, cmd+q, alt+left). cmd = Command, alt = Option.", schema({"keys": {"type": "string"}}, ["keys"]), t_key),
]
BY = {n: fn for n, _, _, fn in TOOLS}

def handle(m):
    mid, method, p = m.get("id"), m.get("method"), m.get("params") or {}
    if mid is None: return None                                   # notification: no reply
    ok = lambda r: {"jsonrpc": "2.0", "id": mid, "result": r}
    if method == "initialize":
        return ok({"protocolVersion": p.get("protocolVersion", "2025-03-26"), "capabilities": {"tools": {}},
                   "serverInfo": {"name": "mac-desktop", "version": "1.2.0"}, "instructions": INSTRUCTIONS})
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
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
