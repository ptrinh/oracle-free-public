#!/bin/bash
# Budget of 1 USD/month, email when actual spend > 0.01 USD.
# Run: OCI_CLI_KEY_FILE=~/.oci/key.pem ./budget.sh
set -euo pipefail
cd "$(dirname "$0")"
source ./${OCI_ENV:-env.sh}
export OCI_CLI_KEY_FILE="${OCI_CLI_KEY_FILE:?path to your API private key}"
export PYTHONWARNINGS=ignore
T="$OCI_CLI_TENANCY"
BID=$(oci budgets budget budget create -c "$T" --display-name free-guard --amount 1 --reset-period MONTHLY \
        --target-type COMPARTMENT --targets "[\"$T\"]" --query 'data.id' --raw-output)
oci budgets budget alert-rule create --budget-id "$BID" --display-name any-spend --type ACTUAL \
  --threshold 0.01 --threshold-type ABSOLUTE --recipients "$ALERT_EMAIL" \
  --message "Oracle Cloud has incurred actual spend > 0.01 USD"
echo "Budget: $BID"
