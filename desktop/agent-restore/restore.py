#!/usr/bin/env python3
"""Đưa desktop của user `agent` (A1) về bản gốc: thư mục home, crontab, tiến trình, file tạm.
Chạy dưới quyền chính `agent` (không root). Bản gốc ở /opt/agent-baseline (root sở hữu, agent chỉ đọc),
tạo bằng capture.sh từ máy chủ A1. Những thứ trong KEEP không bao giờ bị đụng tới (các agent đang chạy thật,
máy chủ MCP, phiên desktop). Dùng: restore.py [--dry-run]"""
import fnmatch, os, re, shutil, signal, stat, subprocess, sys, time

HOME = "/home/agent"
BASE = "/opt/agent-baseline"
DRY = "--dry-run" in sys.argv

# Đường dẫn (tương đối với home, so khớp kiểu glob) được giữ nguyên, kể cả mọi thứ bên trong.
KEEP = [
    "mcp", "agent-check",   # máy chủ MCP + thư mục các agent chạy thật của bạn (thêm vào đây)
    ".claude", ".claude.json", ".bun", ".npm", ".cache/claude-cli-nodejs",        # Claude Code của telegram-agent
    ".gnupg", ".ssh", ".gitconfig", ".config/gh", "bin",  # danh tính và công cụ triển khai
    ".cache/ms-playwright-mcp",                                                   # hồ sơ Chrome của a1-browser (đang chạy)
    ".Xauthority", ".ICEauthority", ".dbus", "thinclient_drives", ".xorgxrdp.*",  # phiên desktop đang mở
    ".cache/sessions",
]
# Tiến trình của agent được để yên (so với dòng lệnh).
KEEP_PROC = re.compile(r"Xorg|xfce|xfwm4|xfsettingsd|xfdesktop|Thunar|xrdp|dbus|fcitx|xdg-|gpg-agent|notifyd|"
                       r"wrapper-2\.0|pulseaudio|pipewire|at-spi|gvfs|dconf|desk-mcp\.py|win-desk-mcp\.py|xfreerdp3|Xvfb :5[0-9]|playwright-mcp|"
                       r"ms-playwright-mcp|claude --channels|bun |bun$|server\.ts|tmux|"
                       r"agent-check|start\.sh|restore\.py|ssh-agent")
# Mục trong thư mục tạm được giữ (thuộc phiên desktop / agent đang chạy).
KEEP_TMP = re.compile(r"^(\.X\d+-lock|tmux-\d+|dbus-.*|pulse-.*|\.xfsm-ICE-.*|\.ICE-unix|\.X11-unix|\.?com\.google\.Chrome.*|"
                      r".*\.lock|claude-\d+|cc-socks|playwright.*|ssh-.*|runtime-.*|tg-.*)$")

def keep(rel):
    first = rel.split("/")[0]
    for k in KEEP:
        if "/" in k:
            if rel == k or rel.startswith(k + "/"): return True
        elif fnmatch.fnmatch(first, k): return True
    return False

log = []
def act(msg, fn=None):
    log.append(msg)
    if not DRY and fn:
        try: fn()
        except Exception as e: log.append(f"  lỗi: {e}")

def same(a, b):
    try: sa, sb = os.lstat(a), os.lstat(b)
    except FileNotFoundError: return False
    if stat.S_IFMT(sa.st_mode) != stat.S_IFMT(sb.st_mode): return False
    if stat.S_ISLNK(sa.st_mode): return os.readlink(a) == os.readlink(b)
    if stat.S_ISDIR(sa.st_mode): return True
    return sa.st_size == sb.st_size and int(sa.st_mtime) == int(sb.st_mtime)

def rm(p):
    if os.path.isdir(p) and not os.path.islink(p):
        for root, dirs, files in os.walk(p):                 # mở quyền ghi để xoá được thư mục chỉ-đọc (vd. bản Go tải về)
            for d in dirs:
                try: os.chmod(os.path.join(root, d), 0o700)
                except OSError: pass
        os.chmod(p, 0o700); shutil.rmtree(p)
    else: os.unlink(p)

def kill_procs():
    me = os.getpid(); anc = set()
    p = me
    while p > 1:                                          # không giết chính mình và tiến trình cha (máy chủ MCP gọi lệnh này)
        anc.add(p)
        try: p = int(open(f"/proc/{p}/stat").read().rsplit(")", 1)[1].split()[1])
        except Exception: break
    uid = os.getuid(); victims = []
    for d in os.listdir("/proc"):
        if not d.isdigit() or int(d) in anc: continue
        try:
            if os.stat(f"/proc/{d}").st_uid != uid: continue
            cmd = open(f"/proc/{d}/cmdline", "rb").read().replace(b"\0", b" ").decode(errors="replace").strip()
        except Exception: continue
        if not cmd or KEEP_PROC.search(cmd): continue
        if "chrome" in cmd and "ms-playwright" in cmd: continue
        victims.append((int(d), cmd))
    for pid, cmd in victims: act(f"dừng tiến trình {pid}: {cmd[:90]}", lambda pid=pid: os.kill(pid, signal.SIGTERM))
    if victims and not DRY:
        time.sleep(2)
        for pid, _ in victims:
            try: os.kill(pid, signal.SIGKILL)
            except ProcessLookupError: pass

def restore_home():
    base = os.path.join(BASE, "home")
    if not os.path.isdir(base): sys.exit("không có bản gốc trong " + base)
    # 1. Xoá những gì không có trong bản gốc.
    for root, dirs, files in os.walk(HOME, topdown=True):
        for d in [d for d in dirs if os.path.islink(os.path.join(root, d))]: dirs.remove(d); files.append(d)   # liên kết tới thư mục: xử lý như file
        rel_root = os.path.relpath(root, HOME); rel_root = "" if rel_root == "." else rel_root + "/"
        for name in list(dirs) + files:
            rel = rel_root + name
            if keep(rel):
                if name in dirs: dirs.remove(name)
                continue
            if not os.path.lexists(os.path.join(base, rel)):
                act(f"xoá {rel}", lambda p=os.path.join(HOME, rel): rm(p))
                if name in dirs: dirs.remove(name)
    # 2. Chép lại những gì khác hoặc thiếu so với bản gốc.
    for root, dirs, files in os.walk(base, topdown=True):
        for d in [d for d in dirs if os.path.islink(os.path.join(root, d))]: dirs.remove(d); files.append(d)
        rel_root = os.path.relpath(root, base); rel_root = "" if rel_root == "." else rel_root + "/"
        for name in list(dirs):
            rel = rel_root + name
            if keep(rel): dirs.remove(name); continue
            dst = os.path.join(HOME, rel)
            if os.path.lexists(dst) and not (os.path.isdir(dst) and not os.path.islink(dst)):
                act(f"thay {rel} bằng thư mục", lambda d=dst: rm(d))
            if not os.path.isdir(dst):
                act(f"tạo {rel}/", lambda d=dst, s=os.path.join(root, name): (os.makedirs(d, exist_ok=True), shutil.copystat(s, d)))
        for name in files:
            rel = rel_root + name
            if keep(rel): continue
            src, dst = os.path.join(root, name), os.path.join(HOME, rel)
            if same(src, dst): continue
            def cp(src=src, dst=dst):
                if os.path.lexists(dst): rm(dst)
                if os.path.islink(src): os.symlink(os.readlink(src), dst)
                else: shutil.copy2(src, dst); os.chmod(dst, os.lstat(src).st_mode & 0o7777 | stat.S_IWUSR)
            act(f"khôi phục {rel}", cp)

def clean_tmp():
    uid = os.getuid()
    for t in ("/tmp", "/var/tmp", "/dev/shm"):
        try: names = os.listdir(t)
        except OSError: continue
        for n in names:
            p = os.path.join(t, n)
            try:
                if os.lstat(p).st_uid != uid or KEEP_TMP.match(n): continue
            except OSError: continue
            act(f"xoá {p}", lambda p=p: rm(p))

def restore_cron():
    want = open(os.path.join(BASE, "crontab")).read()
    have = subprocess.run(["crontab", "-l"], capture_output=True, text=True).stdout
    if want != have:
        act("khôi phục crontab", lambda: subprocess.run(["crontab", os.path.join(BASE, "crontab")], check=True))

if __name__ == "__main__":
    if os.getuid() == 0 or os.path.expanduser("~") != HOME:
        sys.exit("chỉ chạy dưới quyền user agent")
    kill_procs(); restore_home(); clean_tmp(); restore_cron()
    print(("[thử, chưa làm gì] " if DRY else "") + f"{len(log)} thay đổi")
    print("\n".join(log[:200]) + ("\n…" if len(log) > 200 else ""))
