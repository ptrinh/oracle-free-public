#!/bin/bash
# Weekly (cron: 0 8 * * 1): look at GlitchTip issues that are unresolved and were seen in the last 7 days, let Claude try a
# fix in a clean shallow clone, then THIS SCRIPT (not Claude) creates branch glitchtip/<id>, pushes it and opens a DRAFT
# pull request. It never pushes the default branch, never merges, never deploys. The only change it makes in GlitchTip:
# an issue Claude is sure needs nobody's attention is marked "ignored". A summary goes to Telegram.
#
# What Claude gets: Read/Edit/Write/Grep/Glob inside the clone only (no shell, no network, no MCP), and the issue report is
# passed as untrusted data between nonce markers. Before anything leaves the machine the script checks the size of the
# change, refuses CI files / lockfiles / key files, and scans the diff and PR text for anything that looks like a secret.
#
#   ./run.sh            real run        ./run.sh --dry   diagnose + fix in the clone, NO push, NO PR, no state written
# Pause: touch state/off
# Setup: cp config.example.env config.env; cp projects.example.json projects.json (GlitchTip project slug -> owner/repo);
#        put a GlitchTip API token in glitchtip.token; chmod 600 config.env *.token
# Needs: claude (logged in), gh (logged in; or a per-owner token in gh-<owner>.token), python3, flock, curl.
D=$(cd "$(dirname "$0")" && pwd); cd "$D" || exit 1
export LANG=C.UTF-8 PATH="$HOME/.bun/bin:$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin"
set -a; . ./config.env || { echo "copy config.example.env to config.env first"; exit 1; }; set +a
mkdir -p state repos logs state/no-telegram; export TELEGRAM_STATE_DIR=$D/state/no-telegram
DRY=0; [ "$1" = "--dry" ] && DRY=1
MODEL=${GT_MODEL:-opus}; PER_ISSUE_TIMEOUT=1500
[ -e state/off ] && { echo "paused (state/off)"; exit 0; }
exec 9>.lock; flock -n 9 || { echo "another run is in progress"; exit 0; }
tg() {
  [ -n "$TG_TOKEN" ] && [ -n "$TG_CHAT" ] || return 1      # token goes through a curl config on stdin, not the command line
  printf 'url = "https://api.telegram.org/bot%s/sendMessage"\n' "$TG_TOKEN" | curl -fsS -m 20 -K - --data-urlencode "chat_id=$TG_CHAT" \
    --data-urlencode "disable_web_page_preview=true" --data-urlencode "text=$(printf '%s' "$1" | head -c 3900)" >/dev/null 2>&1 || return 1
  [ -z "$TG_LOG_CMD" ] || printf '%s' "$1" | sh -c "$TG_LOG_CMD" >/dev/null 2>&1 || true
}
log() { echo "$(date -Is) $*" >> run.log; }
stats=$(python3 fetch.py 2>>run.err) || { log "fetch failed: $stats"; tg "🔴 glitchtip-agent: could not fetch issues from GlitchTip ($stats). Token expired, or GlitchTip is down?"; exit 1; }
log "fetch $stats dry=$DRY"
n=$(python3 -c "import json;print(len(json.load(open('issues.json'))['issues']))")
report=()
# Claude may not read where logins live; edits are confined to the clone (acceptEdits); no Bash, no network
SETTINGS='{"permissions":{"deny":["Read(/'"$HOME"'/.config/**)","Read(/'"$HOME"'/.claude/**)","Read(/'"$HOME"'/.ssh/**)","Read(/'"$D"'/*.token)","Read(/'"$D"'/config.env)","Read(/'"$HOME"'/.git-credentials)","Read(/'"$HOME"'/.netrc)"]}}'
leak() {  # $1 = a text file about to leave the machine -> 0 if it contains something that looks like a secret
  local f; grep -q -E 'gh[opsu]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|[0-9]{8,}:[A-Za-z0-9_-]{30,}|-----BEGIN [A-Z ]*PRIVATE KEY|sk-ant-[A-Za-z0-9_-]{20,}' "$1" && return 0
  for f in $D/*.token; do [ -s "$f" ] && grep -q -F "$(cat "$f")" "$1" && return 0; done
  return 1
}
for k in $(seq 0 $((n-1))); do
  python3 - "$k" > state/cur.env <<'P'
import json, sys, shlex
i = json.load(open('issues.json'))['issues'][int(sys.argv[1])]
json.dump(i, open('state/cur.json', 'w'), ensure_ascii=False, indent=1)
for k in ('id', 'project', 'repo', 'title', 'level', 'count', 'url'): print("I_%s=%s" % (k.upper(), shlex.quote(str(i.get(k) or ''))))
P
  . state/cur.env
  [[ "$I_ID" =~ ^[0-9]+$ ]] || continue
  head="• [$I_PROJECT] $(printf '%s' "$I_TITLE" | cut -c1-90) ($I_LEVEL, seen $I_COUNT times)"
  mark() { [ $DRY = 1 ] || python3 - "$I_ID" "$1" "$2" <<'P'
import json, sys, time
p = 'state/handled.json'
try: h = json.load(open(p))
except Exception: h = {}
h[sys.argv[1]] = {"at": int(time.time()), "result": sys.argv[2], "pr": sys.argv[3]}
json.dump(h, open(p, 'w'), indent=1)
P
  }
  if [ -z "$I_REPO" ]; then report+=("$head"$'\n'"  ↳ no repository known for this project (add it to projects.json). $I_URL"); mark unmapped ""; continue; fi
  [[ "$I_REPO" =~ ^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$ ]] || continue
  # a separate token per repository owner if present (gh-<owner>.token, mode 600); otherwise the default gh login
  unset GH_TOKEN; [ -s "$D/gh-${I_REPO%%/*}.token" ] && export GH_TOKEN=$(cat "$D/gh-${I_REPO%%/*}.token")
  br="glitchtip/$I_ID"; R="repos/${I_REPO#*/}"
  pr=$(gh pr list -R "$I_REPO" --head "$br" --state all --json url -q '.[0].url' 2>/dev/null)
  if [ -n "$pr" ]; then report+=("$head"$'\n'"  ↳ a pull request already exists: $pr"); mark existing "$pr"; continue; fi
  if [ ! -d "$R/.git" ]; then gh repo clone "$I_REPO" "$R" -- --depth 1 >>run.err 2>&1 || { report+=("$head"$'\n'"  ↳ could not clone $I_REPO"); continue; }; fi
  def=$(git -C "$R" remote show origin 2>/dev/null | sed -n 's/.*HEAD branch: //p'); [ -n "$def" ] || def=main
  git -C "$R" fetch -q --depth 1 origin "$def" >>run.err 2>&1 && git -C "$R" checkout -q -f -B "$def" FETCH_HEAD >>run.err 2>&1 && git -C "$R" clean -q -fdx >>run.err 2>&1 \
    || { report+=("$head"$'\n'"  ↳ could not update the clone of $I_REPO"); continue; }
  nonce=$(head -c 6 /dev/urandom | od -An -tx1 | tr -d ' \n')
  out=$(cd "$R" && timeout $PER_ISSUE_TIMEOUT claude -p "$(cat $D/prompt.md)

Project: $I_PROJECT   Repository: $I_REPO   Default branch: $def

BEGIN REPORT $nonce
$(head -c 14000 $D/state/cur.json)
END REPORT $nonce" --model "$MODEL" --max-turns 60 --tools "Read,Edit,Write,Grep,Glob" --permission-mode acceptEdits \
      --settings "$SETTINGS" --strict-mcp-config --no-session-persistence </dev/null 2>>$D/run.err)
  rc=$?; printf '%s\n' "$out" > "logs/$I_ID.out"
  python3 - "logs/$I_ID.out" > state/res.env <<'P'
import json, re, sys, shlex
t = open(sys.argv[1]).read(); m = re.search(r"\{.*\}", t, re.S); d = {}
try: d = json.loads(m.group(0)) if m else {}
except Exception: d = {}
if not isinstance(d, dict): d = {}
print("R_IGNORE=%s" % ("1" if d.get("ignore") is True and d.get("decision") == "nofix" else "0"))
for k in ('decision', 'title', 'root_cause', 'change', 'risk', 'summary', 'human_action'):
    print("R_%s=%s" % (k.upper(), shlex.quote(re.sub(r"\s+", " ", str(d.get(k) or ""))[:700])))
P
  . state/res.env
  changed=$(git -C "$R" status --porcelain | wc -l)
  if [ $rc -ne 0 ] || [ -z "$R_DECISION" ]; then
    git -C "$R" checkout -q -f . ; git -C "$R" clean -q -fd
    report+=("$head"$'\n'"  ↳ Claude returned no result (rc=$rc); will retry next week. $I_URL"); log "issue $I_ID rc=$rc no result"; continue
  fi
  if [ "$R_DECISION" != fix ] || [ "$changed" -eq 0 ]; then
    git -C "$R" checkout -q -f . ; git -C "$R" clean -q -fd
    ig=""
    if [ "$R_IGNORE" = 1 ]; then
      if [ $DRY = 1 ]; then ig=" (dry run: would be marked ignored in GlitchTip)"
      elif python3 fetch.py ignore "$I_ID" >>run.err 2>&1; then ig=" → marked IGNORED in GlitchTip (new occurrences are still counted; reopen it there if needed)"
      else ig=" (tried to mark it ignored but GlitchTip refused)"; fi
    fi
    report+=("$head"$'\n'"  ↳ not fixed: $R_SUMMARY${R_HUMAN_ACTION:+ To do: $R_HUMAN_ACTION}$ig $I_URL"); mark "nofix$([ "$R_IGNORE" = 1 ] && echo -ignored)" ""; log "issue $I_ID nofix ignore=$R_IGNORE"; continue
  fi
  # gates before anything leaves the machine: size of the change, sensitive files, secrets
  git -C "$R" add -A; files=$(git -C "$R" diff --cached --name-only); nf=$(printf '%s\n' "$files" | grep -c .); nl=$(git -C "$R" diff --cached --numstat | awk '{s+=$1+$2} END{print s+0}')
  git -C "$R" diff --cached > state/diff.txt
  printf '%s\n%s\n%s\n%s\n' "$R_TITLE" "$R_ROOT_CAUSE" "$R_CHANGE" "$R_RISK" > state/body.txt
  why=""
  [ "$nf" -gt 6 ] || [ "$nl" -gt 200 ] && why="change too large ($nf files, $nl lines)"
  printf '%s\n' "$files" | grep -q -E '^\.github/|(^|/)\.env|\.(pem|p8|p12|jks|keystore)$|(^|/)(package-lock\.json|yarn\.lock|pnpm-lock\.yaml|Podfile\.lock|Cargo\.lock)$' && why="touches files that must not be edited (CI, keys, lockfiles)"
  leak state/diff.txt && why="the diff contains something that looks like a secret"; leak state/body.txt && why="the description contains something that looks like a secret"
  if [ -n "$why" ]; then
    git -C "$R" reset -q --hard; git -C "$R" clean -q -fd
    report+=("$head"$'\n'"  ↳ a fix was written but blocked: $why. $I_URL"); mark blocked ""; log "issue $I_ID blocked: $why"; continue
  fi
  if [ $DRY = 1 ]; then
    cp state/diff.txt "logs/$I_ID.diff"; git -C "$R" reset -q --hard; git -C "$R" clean -q -fd
    report+=("$head"$'\n'"  ↳ (dry run) would open PR \"$R_TITLE\": $R_SUMMARY — $nf files, $nl lines, see logs/$I_ID.diff"); continue
  fi
  title=$(printf '%s' "${R_TITLE:-Fix GlitchTip issue $I_ID}" | cut -c1-70)
  body="Automated fix proposal for GlitchTip issue $I_ID ($I_LEVEL, seen $I_COUNT times). **Not tested: written without running the code. Review before merging.**

**Root cause:** $R_ROOT_CAUSE

**Change:** $R_CHANGE

**Please double-check:** $R_RISK

🤖 Generated with [Claude Code](https://claude.com/claude-code) by the weekly glitchtip-agent"
  if git -C "$R" checkout -q -b "$br" && git -C "$R" -c user.name="glitchtip-agent" -c user.email="noreply@example.com" commit -q -m "$title" -m "GlitchTip issue $I_ID. Automated proposal, untested." \
     && git -C "$R" push -q origin "$br" >>run.err 2>&1 && pr=$(gh pr create -R "$I_REPO" --head "$br" --base "$def" --draft --title "$title" --body "$body" 2>>run.err); then
    report+=("$head"$'\n'"  ↳ draft PR opened: $pr"$'\n'"  $R_SUMMARY"); mark pr "$pr"; log "issue $I_ID pr $pr"
  else
    report+=("$head"$'\n'"  ↳ a fix was written but push / PR creation failed (see run.err). $I_URL"); log "issue $I_ID push/pr failed"
  fi
  git -C "$R" checkout -q -f "$def" 2>/dev/null; git -C "$R" branch -q -D "$br" 2>/dev/null; git -C "$R" clean -q -fd
done
unset GH_TOKEN; rm -f state/cur.env state/res.env state/diff.txt state/body.txt
msg="🧹 GlitchTip this week$([ $DRY = 1 ] && echo ' (DRY RUN, no PRs)'): $(python3 -c "
import json;s=json.load(open('issues.json'))['stats']
print('%d unresolved · looked at %d · skipped: %d not errors (info), %d not seen recently, %d handled recently · still waiting %d' % (s['unresolved'], s['selected'], s['noise'], s['old'], s['handled'], s['waiting']))")"
[ ${#report[@]} -gt 0 ] && msg="$msg"$'\n\n'"$(printf '%s\n' "${report[@]}")"
printf '%s\n' "$msg"; tg "$msg" || log "telegram failed"
date +%s > state/last_run
