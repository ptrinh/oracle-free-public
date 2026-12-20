#!/bin/bash
# Replace a1-main's ephemeral IP with a reserved IP (OCI cannot convert in place → the address WILL CHANGE).
set -uo pipefail
cd "$(dirname "$0")"; source ./${OCI_ENV:-env.sh}
export OCI_CLI_KEY_FILE="${OCI_CLI_KEY_FILE:?path to your API private key}" PYTHONWARNINGS=ignore SUPPRESS_LABEL_WARNING=True
T=$OCI_CLI_TENANCY
ID=$(oci compute instance list -c $T --display-name "$A1_NAME" --lifecycle-state RUNNING --query 'data[0].id' --raw-output)
VNIC=$(oci compute instance list-vnics --instance-id $ID --query 'data[0].id' --raw-output)
PRIV=$(oci network private-ip list --vnic-id $VNIC --query 'data[?"is-primary"]|[0].id' --raw-output)
OLD=$(oci network public-ip get --private-ip-id $PRIV --query 'data.{id:id,life:lifetime,ip:"ip-address"}' 2>/dev/null)
echo "current: $OLD"
echo "$OLD" | grep -q RESERVED && { echo "already reserved"; exit 0; }
echo "reserved-ip limit:"; oci limits resource-availability get -c $T --service-name vcn --limit-name reserved-public-ip-count --query 'data.{avail:available,used:used}' 2>&1 | tr -d '\n '; echo
OLDID=$(echo "$OLD" | python3 -c 'import sys,json;print(json.load(sys.stdin)["id"])')
oci network public-ip delete --public-ip-id "$OLDID" --force --wait-for-state TERMINATED >/dev/null 2>&1; echo "delete ephemeral: $?"
if ! oci network public-ip create -c $T --lifetime RESERVED --private-ip-id $PRIV --display-name "${A1_NAME}-ip" --wait-for-state ASSIGNED \
     --query 'data.{ip:"ip-address",life:lifetime,state:"lifecycle-state"}' 2>/tmp/rip.err; then
  echo "RESERVED IP CREATION FAILED: $(grep -m1 message /tmp/rip.err) → re-attaching ephemeral"
  oci network public-ip create -c $T --lifetime EPHEMERAL --private-ip-id $PRIV --query 'data."ip-address"'
fi
