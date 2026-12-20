#!/usr/bin/env python3
"""desk-mcp — máy chủ MCP (Streamable HTTP, không trạng thái) cho phép Claude nhìn và điều khiển
desktop XFCE của user đang chạy nó (user `agent` trong container a1-desktop).
Chỉ dùng thư viện chuẩn + GdkPixbuf (thu nhỏ ảnh). Nghe ở 0.0.0.0:8932, đường dẫn /mcp.
Xác thực (Bearer token) làm ở cổng Caddy phía trước, không làm ở đây."""
import base64, json, os, re, subprocess, sys, tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("DESK_MCP_PORT", "8932"))
MAXW = 1280          # ảnh gửi cho Claude rộng tối đa 1280 px; toạ độ công cụ tính theo ảnh này
INSTRUCTIONS = (
    "Điều khiển màn hình desktop Linux (XFCE, ARM64) của user `agent` trên máy Oracle A1. "
    "Quy trình: screenshot → xem ảnh → một thao tác → screenshot lại để kiểm tra. "
    "Toạ độ x,y tính theo điểm ảnh của ảnh screenshot gần nhất. "
    "Không nhập mật khẩu, mã OTP hay thông tin thanh toán; không đóng cửa sổ không phải mình mở. "
    "Việc chỉ cần trình duyệt thì ưu tiên bộ công cụ trình duyệt (a1-browser) nếu có.")

def session_env():
    """Mượn DISPLAY/XAUTHORITY/DBUS của phiên desktop đang mở (giống lệnh `desk`)."""
    env = dict(os.environ)
    if not env.get("DISPLAY"):
        p = subprocess.run(["pgrep", "-u", str(os.getuid()), "-x", "xfce4-panel"], capture_output=True, text=True).stdout.split()
        if not p: raise RuntimeError("chưa có phiên desktop nào đang mở")
        for kv in open(f"/proc/{p[0]}/environ", "rb").read().split(b"\0"):
            k, _, v = kv.decode(errors="replace").partition("=")
            if k in ("DISPLAY", "XAUTHORITY", "DBUS_SESSION_BUS_ADDRESS"): env[k] = v
    return env

def run(args, timeout=20):
    r = subprocess.run(args, capture_output=True, text=True, timeout=timeout, env=session_env())
    if r.returncode != 0: raise RuntimeError((r.stderr or r.stdout or f"lỗi {r.returncode}").strip()[:500])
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
        text(f"Ảnh {pb.get_width()}x{pb.get_height()} (màn hình thật {w}x{h}). Dùng toạ độ của ảnh này.")

BTN = {"left": "1", "middle": "2", "right": "3"}
def t_click(a):
    x, y = real(a["x"], a["y"]); b = BTN.get(a.get("button", "left"), "1")
    rep = ["--repeat", "2", "--delay", "120"] if a.get("double") else []
    run(["xdotool", "mousemove", x, y, "click"] + rep + [b]); return text("đã bấm")
def t_move(a):
    run(["xdotool", "mousemove", *real(a["x"], a["y"])]); return text("đã di chuột")
def t_drag(a):
    run(["xdotool", "mousemove", *real(a["x1"], a["y1"]), "mousedown", "1", "mousemove", *real(a["x2"], a["y2"]), "mouseup", "1"]); return text("đã kéo")
def t_scroll(a):
    if "x" in a and "y" in a: run(["xdotool", "mousemove", *real(a["x"], a["y"])])
    n = str(min(30, max(1, int(a.get("amount", 3)))))
    run(["xdotool", "click", "--repeat", n, "4" if a.get("direction") == "up" else "5"]); return text("đã cuộn")
def t_type(a):
    s = subprocess.run(["fcitx5-remote"], capture_output=True, text=True, env=session_env()).stdout.strip()
    if s == "2": run(["fcitx5-remote", "-c"])      # tắt bộ gõ tiếng Việt để không bị bỏ dấu
    try: run(["xdotool", "type", "--delay", "25", "--", str(a["text"])], timeout=120)
    finally:
        if s == "2": run(["fcitx5-remote", "-o"])
    return text("đã gõ")
def t_key(a):
    keys = str(a["keys"]).split()
    if not keys or not all(re.fullmatch(r"[A-Za-z0-9_+]+", k) for k in keys): raise RuntimeError("keys không hợp lệ (vd: ctrl+l, Return, alt+F4)")
    run(["xdotool", "key", "--"] + keys); return text("đã bấm phím")
def t_windows(a):
    out = []
    for w in subprocess.run(["xdotool", "search", "--onlyvisible", "--name", ".+"], capture_output=True, text=True, env=session_env()).stdout.split():
        n = subprocess.run(["xdotool", "getwindowname", w], capture_output=True, text=True, env=session_env()).stdout.strip()
        if n: out.append(f"{w}  {n}")
    return text("\n".join(out) or "(không có cửa sổ)")
def t_focus(a):
    if not re.fullmatch(r"\d+", str(a["id"])): raise RuntimeError("id phải là số")
    run(["xdotool", "windowactivate", "--sync", str(a["id"])]); return text("đã chọn cửa sổ")
def apps():
    import gi; gi.require_version("Gio", "2.0")
    from gi.repository import Gio
    return {i.get_id(): i for i in Gio.AppInfo.get_all() if i.should_show()}
def t_list_apps(a):
    return text("\n".join(f"{k}  —  {v.get_display_name()}" for k, v in sorted(apps().items())))
def t_launch(a):
    # Chỉ mở ứng dụng đã cài (theo mục .desktop), không chạy lệnh tuỳ ý.
    app = str(a["app"]); 
    if app not in apps(): raise RuntimeError("không có ứng dụng này; gọi list_apps để xem tên")
    code = ("import gi,sys;gi.require_version('Gio','2.0');from gi.repository import Gio;"
            "Gio.DesktopAppInfo.new(sys.argv[1]).launch([],None)")
    subprocess.Popen([sys.executable, "-c", code, app], env=session_env(), start_new_session=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return text(f"đã mở {app}")

def t_shell(a):
    """Chạy lệnh bash dưới quyền user đang chạy máy chủ này (agent: không sudo, không Docker)."""
    import signal
    cmd = str(a["command"]); tmo = min(600, max(1, int(a.get("timeout_seconds", 60))))
    cwd = os.path.expanduser(str(a.get("cwd") or "~"))
    try: env = session_env()
    except Exception: env = dict(os.environ)                      # không có phiên desktop vẫn chạy được lệnh
    p = subprocess.Popen(["bash", "-lc", cmd], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
    try: out, _ = p.communicate(timeout=tmo); note = f"[exit {p.returncode}]"
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL); out, _ = p.communicate(); note = f"[quá {tmo} giây, đã dừng]"
    s = out.decode(errors="replace"); LIM = 30000
    if len(s) > LIM: s = f"[… bỏ {len(s) - LIM} ký tự đầu]\n" + s[-LIM:]
    return text(s + ("" if s.endswith("\n") or not s else "\n") + note)

def t_restore(a):
    """Đưa desktop của agent về bản gốc (/opt/agent-baseline, tạo bằng agent-restore/capture.sh trên máy chủ A1)."""
    args = ["python3", "/opt/agent-baseline/restore.py"] + (["--dry-run"] if a.get("dry_run") else [])
    r = subprocess.run(args, capture_output=True, text=True, timeout=300)
    out = (r.stdout + r.stderr).strip()
    if r.returncode != 0: raise RuntimeError(out[-3000:] or f"lỗi {r.returncode}")
    return text(out[-20000:])

XY = {"x": {"type": "number"}, "y": {"type": "number"}}
def schema(props, req=()): return {"type": "object", "properties": props, "required": list(req)}
TOOLS = [
 ("screenshot", "Chụp màn hình desktop. Luôn gọi trước khi bấm để lấy toạ độ.", schema({}), t_screenshot),
 ("click", "Bấm chuột tại toạ độ (theo ảnh screenshot).", schema({**XY, "button": {"type": "string", "enum": ["left", "middle", "right"]}, "double": {"type": "boolean"}}, ["x", "y"]), t_click),
 ("move", "Di chuột tới toạ độ.", schema(XY, ["x", "y"]), t_move),
 ("drag", "Kéo chuột trái từ (x1,y1) tới (x2,y2).", schema({k: {"type": "number"} for k in ("x1", "y1", "x2", "y2")}, ["x1", "y1", "x2", "y2"]), t_drag),
 ("scroll", "Cuộn lên/xuống, tuỳ chọn tại toạ độ.", schema({"direction": {"type": "string", "enum": ["up", "down"]}, "amount": {"type": "integer"}, **XY}, ["direction"]), t_scroll),
 ("type", "Gõ văn bản vào cửa sổ đang chọn. Không dùng cho mật khẩu, OTP, thanh toán.", schema({"text": {"type": "string"}}, ["text"]), t_type),
 ("key", "Bấm phím hoặc tổ hợp phím kiểu xdotool, cách nhau bằng dấu cách (vd: ctrl+l Return).", schema({"keys": {"type": "string"}}, ["keys"]), t_key),
 ("windows", "Liệt kê cửa sổ đang hiện (id và tiêu đề).", schema({}), t_windows),
 ("focus", "Chọn cửa sổ theo id từ windows.", schema({"id": {"type": "string"}}, ["id"]), t_focus),
 ("list_apps", "Liệt kê ứng dụng đã cài (tên dùng cho launch).", schema({}), t_list_apps),
 ("shell", "Chạy lệnh bash trên desktop dưới quyền user agent (không sudo, không Docker; Ubuntu 24.04 ARM64). "
           "Trả về stdout+stderr và mã thoát. Mặc định dừng sau 60 giây (tối đa 600): việc dài hơn thì chạy trong tmux rồi đọc kết quả sau. "
           "Không in hay gửi đi token, cookie, mật khẩu.",
  schema({"command": {"type": "string"}, "timeout_seconds": {"type": "integer"}, "cwd": {"type": "string"}}, ["command"]), t_shell),
 ("restore", "Đưa desktop của agent về bản gốc sạch: dừng tiến trình thử nghiệm, xoá file/thư mục không có trong bản gốc "
             "và khôi phục file đã sửa trong home, dọn /tmp, khôi phục crontab. Giữ nguyên máy chủ MCP, các agent đang chạy "
             "(danh sách KEEP trong restore.py), ~/.claude, khoá và phiên desktop. Dùng sau mỗi lần thử nghiệm; "
             "chép kết quả cần giữ ra ngoài trước. dry_run=true để chỉ xem sẽ thay đổi gì.",
  schema({"dry_run": {"type": "boolean"}}), t_restore),
 ("launch", "Mở một ứng dụng đã cài theo tên từ list_apps (vd: google-chrome.desktop).", schema({"app": {"type": "string"}}, ["app"]), t_launch),
]
BY = {n: fn for n, _, _, fn in TOOLS}

def handle(m):
    mid, method, p = m.get("id"), m.get("method"), m.get("params") or {}
    if mid is None: return None                                   # thông báo: không trả lời
    ok = lambda r: {"jsonrpc": "2.0", "id": mid, "result": r}
    if method == "initialize":
        return ok({"protocolVersion": p.get("protocolVersion", "2025-03-26"), "capabilities": {"tools": {}},
                   "serverInfo": {"name": "a1-desktop", "version": "1.2.0"}, "instructions": INSTRUCTIONS})
    if method == "ping": return ok({})
    if method == "tools/list":
        return ok({"tools": [{"name": n, "description": d, "inputSchema": s} for n, d, s, _ in TOOLS]})
    if method == "tools/call":
        fn = BY.get(p.get("name"))
        if not fn: return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": "không có công cụ này"}}
        try: return ok({"content": fn(p.get("arguments") or {})})
        except Exception as e: return ok({"content": text(f"Lỗi: {e}"), "isError": True})
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "method not found"}}

class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def send(self, code, body=b"", ctype="application/json"):
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        if self.path == "/health": return self.send(200, b"ok", "text/plain")
        self.send(405)                                            # không có luồng SSE do máy chủ khởi xướng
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
