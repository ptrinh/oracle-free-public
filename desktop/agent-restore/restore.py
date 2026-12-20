#!/usr/bin/env python3
"""Reset the `agent` user's desktop (A1) to the baseline: home directory, crontab, processes, temp files.
Runs as `agent` itself (not root). The baseline lives in /opt/agent-baseline (owned by root, read-only for agent),
created by capture.sh from the A1 host. Anything in KEEP is never touched (agents doing real work,
the MCP servers, the desktop session). Usage: restore.py [--dry-run]"""
import fnmatch, os, re, shutil, signal, stat, subprocess, sys, time

HOME = "/home/agent"
BASE = "/opt/agent-baseline"
DRY = "--dry-run" in sys.argv

# Paths (relative to home, glob-matched) that are kept as is, including everything inside.
KEEP = [
    "mcp", "agent-check",   # MCP servers + folders of your real running agents (add yours here)
    ".claude", ".claude.json", ".bun", ".npm", ".cache/claude-cli-nodejs",        # telegram-agent's Claude Code
    ".gnupg", ".ssh", ".gitconfig", ".config/gh", "bin",  # identity and deployment tools
    ".cache/ms-playwright-mcp",                                                   # a1-browser's Chrome profile (in use)
    ".Xauthority", ".ICEauthority", ".dbus", "thinclient_drives", ".xorgxrdp.*",  # the open desktop session
    ".cache/sessions",
]
# Agent processes that are left alone (matched against the command line).
KEEP_PROC = re.compile(r"Xorg|xfce|xfwm4|xfsettingsd|xfdesktop|Thunar|xrdp|dbus|fcitx|xdg-|gpg-agent|notifyd|"
                       r"wrapper-2\.0|pulseaudio|pipewire|at-spi|gvfs|dconf|desk-mcp\.py|win-desk-mcp\.py|xfreerdp3|Xvfb :5[0-9]|playwright-mcp|"
                       r"ms-playwright-mcp|claude --channels|bun |bun$|server\.ts|tmux|"
                       r"agent-check|start\.sh|restore\.py|ssh-agent")
# Temp-dir entries that are kept (they belong to the desktop session / running agents).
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
        except Exception as e: log.append(f"  error: {e}")

def same(a, b):
    try: sa, sb = os.lstat(a), os.lstat(b)
    except FileNotFoundError: return False
    if stat.S_IFMT(sa.st_mode) != stat.S_IFMT(sb.st_mode): return False
    if stat.S_ISLNK(sa.st_mode): return os.readlink(a) == os.readlink(b)
    if stat.S_ISDIR(sa.st_mode): return True
    return sa.st_size == sb.st_size and int(sa.st_mtime) == int(sb.st_mtime)

def rm(p):
    if os.path.isdir(p) and not os.path.islink(p):
        for root, dirs, files in os.walk(p):                 # make writable so read-only folders can be removed (e.g. a downloaded Go toolchain)
            for d in dirs:
                try: os.chmod(os.path.join(root, d), 0o700)
                except OSError: pass
        os.chmod(p, 0o700); shutil.rmtree(p)
    else: os.unlink(p)

def kill_procs():
    me = os.getpid(); anc = set()
    p = me
    while p > 1:                                          # do not kill ourselves or our ancestors (the MCP server that invoked this)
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
    for pid, cmd in victims: act(f"stop process {pid}: {cmd[:90]}", lambda pid=pid: os.kill(pid, signal.SIGTERM))
    if victims and not DRY:
        time.sleep(2)
        for pid, _ in victims:
            try: os.kill(pid, signal.SIGKILL)
            except ProcessLookupError: pass

def restore_home():
    base = os.path.join(BASE, "home")
    if not os.path.isdir(base): sys.exit("no baseline in " + base)
    # 1. Delete whatever is not in the baseline.
    for root, dirs, files in os.walk(HOME, topdown=True):
        for d in [d for d in dirs if os.path.islink(os.path.join(root, d))]: dirs.remove(d); files.append(d)   # symlink to a directory: treat as a file
        rel_root = os.path.relpath(root, HOME); rel_root = "" if rel_root == "." else rel_root + "/"
        for name in list(dirs) + files:
            rel = rel_root + name
            if keep(rel):
                if name in dirs: dirs.remove(name)
                continue
            if not os.path.lexists(os.path.join(base, rel)):
                act(f"delete {rel}", lambda p=os.path.join(HOME, rel): rm(p))
                if name in dirs: dirs.remove(name)
    # 2. Copy back whatever differs from, or is missing compared to, the baseline.
    for root, dirs, files in os.walk(base, topdown=True):
        for d in [d for d in dirs if os.path.islink(os.path.join(root, d))]: dirs.remove(d); files.append(d)
        rel_root = os.path.relpath(root, base); rel_root = "" if rel_root == "." else rel_root + "/"
        for name in list(dirs):
            rel = rel_root + name
            if keep(rel): dirs.remove(name); continue
            dst = os.path.join(HOME, rel)
            if os.path.lexists(dst) and not (os.path.isdir(dst) and not os.path.islink(dst)):
                act(f"replace {rel} with a directory", lambda d=dst: rm(d))
            if not os.path.isdir(dst):
                act(f"create {rel}/", lambda d=dst, s=os.path.join(root, name): (os.makedirs(d, exist_ok=True), shutil.copystat(s, d)))
        for name in files:
            rel = rel_root + name
            if keep(rel): continue
            src, dst = os.path.join(root, name), os.path.join(HOME, rel)
            if same(src, dst): continue
            def cp(src=src, dst=dst):
                if os.path.lexists(dst): rm(dst)
                if os.path.islink(src): os.symlink(os.readlink(src), dst)
                else: shutil.copy2(src, dst); os.chmod(dst, os.lstat(src).st_mode & 0o7777 | stat.S_IWUSR)
            act(f"restore {rel}", cp)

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
            act(f"delete {p}", lambda p=p: rm(p))

def restore_cron():
    want = open(os.path.join(BASE, "crontab")).read()
    have = subprocess.run(["crontab", "-l"], capture_output=True, text=True).stdout
    if want != have:
        act("restore crontab", lambda: subprocess.run(["crontab", os.path.join(BASE, "crontab")], check=True))

if __name__ == "__main__":
    if os.getuid() == 0 or os.path.expanduser("~") != HOME:
        sys.exit("must run as the agent user")
    kill_procs(); restore_home(); clean_tmp(); restore_cron()
    print(("[dry run, nothing changed] " if DRY else "") + f"{len(log)} changes")
    print("\n".join(log[:200]) + ("\n…" if len(log) > 200 else ""))
