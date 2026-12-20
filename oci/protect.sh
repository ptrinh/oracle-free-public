#!/bin/bash
# Create a FULL backup of the a1-main boot volume and convert the current public IP from ephemeral to reserved (same address).
set -uo pipefail
cd "$(dirname "$0")"; source ./env.sh
export OCI_CLI_KEY_FILE="${OCI_CLI_KEY_FILE:?path to your API private key}" PYTHONWARNINGS=ignore SUPPRESS_LABEL_WARNING=True
T=$OCI_CLI_TENANCY; AD=${A1_AD:?set A1_AD in env.sh}
ID=$(oci compute instance list -c $T --display-name "$A1_NAME" --lifecycle-state RUNNING --query 'data[0].id' --raw-output)
BV=$(oci compute boot-volume-attachment list -c $T --availability-domain $AD --instance-id $ID --query 'data[0]."boot-volume-id"' --raw-output)
echo "== existing backups"; oci bv boot-volume-backup list -c $T --query 'data[].{n:"display-name",s:"lifecycle-state",gb:"unique-size-in-gbs"}' --output table
echo "== public ip (before)"
IPJ=$(oci network public-ip get --public-ip-address "$1" --query 'data.{id:id,life:lifetime,state:"lifecycle-state",name:"display-name"}')
echo "$IPJ"; PID=$(echo "$IPJ" | python3 -c 'import sys,json;print(json.load(sys.stdin)["id"])')
if echo "$IPJ" | grep -q EPHEMERAL; then
  oci network public-ip update --public-ip-id "$PID" --lifetime RESERVED --display-name a1-main-ip --force \
    --query 'data.{ip:"ip-address",life:lifetime,state:"lifecycle-state"}' 2>&1 | tail -12
fi
echo "== creating backup"
oci bv boot-volume-backup create --boot-volume-id "$BV" --type FULL --display-name "a1-main-boot-$(date +%F)" \
  --query 'data.{id:id,state:"lifecycle-state",type:type}' 2>&1 | tail -8
