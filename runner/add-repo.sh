#!/bin/bash
# Register one or more repos with the runner host prepared by setup.sh. One runner per repo, because personal
# GitHub accounts have no account-level runners. Run from your workstation (needs `gh` logged in and SSH to the host):
#   RUNNER_HOST=user@your-host ./add-repo.sh <owner/repo> [owner/repo…]
# The registration token goes over stdin, never on a command line. In workflows: runs-on: [self-hosted, arm64-a1]
set -uo pipefail
HOST=${RUNNER_HOST:?user@host of the runner machine (a user with sudo)}
LABELS=${RUNNER_LABELS:-a1,arm64-a1}; NAME=${RUNNER_NAME:-a1-runner}
for REPO in "$@"; do
  TOK=$(gh api -X POST "repos/$REPO/actions/runners/registration-token" --jq .token) || { echo "$REPO: could not get a token"; continue; }
  DIR=${REPO//\//__}
  printf '%s\n' "$TOK" | ssh -o ConnectTimeout=25 "$HOST" \
    "sudo bash -c 'set -euo pipefail; read -r TOK; D=/home/ghrunner/runners/$DIR
      if [ ! -f \$D/.runner ]; then
        sudo -u ghrunner mkdir -p /home/ghrunner/runners; sudo -u ghrunner cp -a /home/ghrunner/actions-runner \$D; rm -f \$D/r.tgz
        cd \$D; sudo -u ghrunner ./config.sh --unattended --url https://github.com/$REPO --token \"\$TOK\" --name $NAME --labels $LABELS --work _work --replace 2>&1 | grep -E \"Runner successfully|rror\" || true
        ./svc.sh install ghrunner >/dev/null 2>&1; ./svc.sh start >/dev/null 2>&1; sleep 4
      fi
      cd \$D; echo \"$REPO: \$(systemctl is-active \$(cat .service))\"'"
done
