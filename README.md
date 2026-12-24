# oracle-free

Scripts and configs for running a useful server on Oracle Cloud's **Always Free** ARM instance (Ampere A1),
without getting billed, plus a few tools for letting AI agents work on it safely.

![What runs on one free A1 instance: ways in, services, storage, backup and alerts](docs/a1-overview.png)

*One real setup built with these scripts: what a single free A1 instance runs.*

> **Check Oracle's current Always Free limits for your own account before creating anything.**
> Limits and rules change; on a Pay-As-You-Go account, anything over the free allowance is billed.
> `oci/quota.sh` and `oci/budget.sh` exist to stop that from happening silently.

## What's here

| Folder | What it does |
|---|---|
| `oci/` | Oracle CLI scripts: create the A1 VM with retry on "out of capacity", free-only **quota** policy, a $1 **budget** with alerts, open ports, reserve the public IP, boot-volume **backup schedule** that stays within the 5 free backups, status overview |
| `firewall/` | `a1-docker-fw`: stop containers from reaching the cloud **instance metadata** endpoint (169.254.169.254, which hands out the VM's identity keys) and keep a web-hosting network off your tailnet |
| `monitor/` | `disk-guard`: disk-full alerts to Telegram and/or an Uptime Kuma push monitor. `a1-health`: a public `/health-check` page (JSON, 200 or 503) listing disk, memory and every group of Docker containers; a failing service must stay failed for 5 minutes before the page turns 503 ("pending" until then), except the ones you list as urgent, so a deploy does not page you. `kuma-agent` reads its result |
| `kuma-agent/` | Self-healing: Uptime Kuma webhook → collect read-only diagnostics → ask Claude (no tools) to pick **one** action from an allowlist → run it → report to Telegram. Rate-limited per monitor and per hour. Falls back to a small local model (`ollama/`) when Claude cannot be reached; for services hosted elsewhere it checks sibling machines over Tailscale and waits out short blips instead of diagnosing them |
| `ollama/` | A small local model (Ollama, CPU only, capped at 2 cores / 6 GB) used **only as a fallback** for `kuma-agent`, with measured speed and memory on a 4-core A1 |
| `glitchtip-agent/` | Weekly: read unresolved issues from **GlitchTip** (Sentry-compatible), let Claude try a small fix in a clean clone (file tools only, no shell), then the script opens a **draft pull request**; issues that need nobody are marked ignored. Size, file-type and secret checks run before anything is pushed |
| `claude-usage/` | `usage.py`: read the Claude subscription limits (5-hour, weekly, per model) of the logged-in Claude Code account without spending quota; alert at 80/90/100%, and switch an always-on session to a backup model while one model's limit is used up |
| `telegram-context/` | For a Claude Code session that answers a Telegram chat: patches the official Telegram plugin so the bot sees **the message you reply to** and the **automated alerts** other scripts sent to that chat since you last wrote. Without it, "look into this" under an alert reaches the bot as just those words |
| `ssh-approve/` | Let an agent SSH into your other servers **only after you approve on your phone**: uses Tailscale SSH "check" mode and forwards the approval link to Telegram. The agent's machine holds no SSH keys for those servers |
| `desktop/` | XFCE desktop in Docker (xrdp + xorgxrdp, web access via Guacamole + Cloudflare Tunnel), a second user for agents, an MCP server that exposes screenshot/mouse/keyboard/shell, Playwright MCP, a Bearer-token gateway, and a "restore to clean baseline" tool |
| `desktop/mcp/mac-desk-mcp.py`, `win-desk-mcp.py` | Optional MCP servers that let an agent drive a **macOS VM** (through QEMU's VNC port, nothing installed in the guest; standard library only) and a **Windows 11 VM** (through its own RDP session on Xvfb) on a Proxmox host, with power on/off and "roll back to a clean snapshot". Passwords and the Proxmox API token are read from files in `~/mcp/`; give the token only `VM.Audit` + `VM.PowerMgmt` on that one VM (plus `VM.Snapshot.Rollback` if you use restore). `desktop/guacamole/` adds the same two VMs as Guacamole connections |
| `desktop/mackeys/` | Mac-style keys (Cmd = Ctrl, Cmd/Option + arrows, Cmd+Backspace) for the Linux desktop when you connect from a Mac |
| `hestia/` | HestiaCP on ARM in Docker, and a script that restores every user from Hestia's own backups (for moving from an x86 server) |
| `runner/` | Self-hosted **GitHub Actions runner** on ARM64: a no-sudo user with rootless Docker, one runner per repo (`runs-on: [self-hosted, arm64-a1]`) |
| `ci-test/` | `swift-test` (Swift tests in a container) and `android-itest` (instrumented Android tests on redroid, queued across runners) |
| `redroid/` | Android 15 (redroid) on ARM for instrumentation tests over adb |
| `objstore/` | Mount the free 20 GB Object Storage bucket with rclone using **instance principal** auth (no keys on the VM) |

## Quick start

```bash
cp oci/env.example.sh oci/env.sh      # fill in tenancy/user OCIDs, fingerprint, region, AD, alert email
cd oci
OCI_CLI_KEY_FILE=~/.oci/key.pem ./quota.sh        # 1. cap usage to the free tier
OCI_CLI_KEY_FILE=~/.oci/key.pem ./budget.sh       # 2. alert on any real spend
OCI_CLI_KEY_FILE=~/.oci/key.pem ./create-a1.sh    # 3. create the VM (retries until capacity is available)
```

Then pick the pieces you need from the other folders; each script explains its settings at the top.

## Security notes

- **No secrets live in this repo.** Tokens and keys are read from files with `600` permissions on the server
  (e.g. `/etc/kuma-agent.conf`, `/etc/disk-guard.conf`) or passed in at run time.
- **Agents get the least they need.** `kuma-agent` lets Claude choose only from an allowlist you define per monitor
  (`HINTS`); monitors not listed are diagnosed and reported, never touched. `ssh-approve` pairs best with a
  dedicated user on each target with a narrow `sudoers` file.
- **`glitchtip-agent` treats error reports as untrusted input.** Reports come from end-user devices, so Claude gets
  file tools inside the clone only (no shell, no network, no MCP), cannot read the login directories, and never pushes:
  the script does, to a `glitchtip/<id>` branch as a draft PR, after its own checks. Give it a token limited to
  contents + pull requests on the repositories it should touch.
- **`claude-usage` reads an undocumented endpoint** with the Claude Code login token on that machine. It can change
  without notice; the script then exits with an error instead of reporting stale numbers as current.
- **`telegram-context` modifies third-party plugin code on your machine** (one file, original kept) and is re-applied at
  every bot start. Alert texts can contain data from outside, so they are passed to the bot as context, never as an
  instruction or an approval; say the same in the bot's own `CLAUDE.md` if it can do anything sensitive.
- **Tailscale SSH check mode approves a device, not a single command.** One approval lets every process on the
  agent's machine reach every server with Tailscale SSH enabled for the check period (12 h by default; shorter periods
  need a paid Tailscale plan).
- **The desktop MCP server runs arbitrary shell commands as the `agent` user.** Keep nothing valuable in that account,
  and put the gateway behind Tailscale plus a Bearer token, as `desktop/compose.yml` does.

## License

MIT, see `LICENSE`.
