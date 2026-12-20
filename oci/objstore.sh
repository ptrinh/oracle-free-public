#!/bin/bash
# Always Free Object Storage bucket (20 GB) for A1, mounted at /storage/oracle1 with rclone.
# The A1 machine authenticates with instance principal (dynamic group + policy), so no secret lives on the machine.
# Run: INSTANCE=<A1 machine OCID> OCI_CLI_KEY_FILE=~/.oci/key.pem ./objstore.sh   (then run ../objstore/setup.sh on the A1 machine)
set -euo pipefail
cd "$(dirname "$0")"; source ./${OCI_ENV:-env.sh}
export OCI_CLI_KEY_FILE="${OCI_CLI_KEY_FILE:?path to your API private key}" PYTHONWARNINGS=ignore SUPPRESS_LABEL_WARNING=True
T=$OCI_CLI_TENANCY
BUCKET=${BUCKET:-a1-storage}
INSTANCE=${INSTANCE:?OCID of the A1 machine}
NS=$(oci os ns get --query data --raw-output)
echo "namespace=$NS"
oci os bucket get -bn "$BUCKET" --query 'data.name' --raw-output 2>/dev/null \
  || oci os bucket create -c "$T" --name "$BUCKET" --public-access-type NoPublicAccess --storage-tier Standard \
       --query 'data.{name:name,tier:"storage-tier",public:"public-access-type"}'
DG=$(oci iam dynamic-group list --name a1-main-dg --query 'data[0].id' --raw-output 2>/dev/null || true)
if [ -z "$DG" ] || [ "$DG" = null ]; then
  oci iam dynamic-group create --name a1-main-dg --description "a1-main machine" \
    --matching-rule "instance.id = '$INSTANCE'" --query 'data.{name:name,rule:"matching-rule"}'
fi
STMTS='["allow dynamic-group a1-main-dg to read buckets in tenancy where target.bucket.name='"'$BUCKET'"'",
 "allow dynamic-group a1-main-dg to manage objects in tenancy where target.bucket.name='"'$BUCKET'"'"]'
PID=$(oci iam policy list -c "$T" --name a1-main-objstore --query 'data[0].id' --raw-output 2>/dev/null || true)
if [ -n "$PID" ] && [ "$PID" != null ]; then
  oci iam policy update --policy-id "$PID" --statements "$STMTS" --version-date "" --force --query 'data.statements'
else
  oci iam policy create -c "$T" --name a1-main-objstore --description "a1-main read/write on bucket $BUCKET" --statements "$STMTS" --query 'data.statements'
fi
