#!/bin/bash
# Bucket Object Storage Always Free (20 GB) cho A1, mount tại /storage/oracle1 bằng rclone.
# Máy A1 xác thực bằng instance principal (dynamic group + policy) nên không có secret nào trên máy.
# Chạy: INSTANCE=<OCID máy A1> OCI_CLI_KEY_FILE=~/.oci/key.pem ./objstore.sh   (rồi chạy ../objstore/setup.sh trên máy A1)
set -euo pipefail
cd "$(dirname "$0")"; source ./${OCI_ENV:-env.sh}
export OCI_CLI_KEY_FILE="${OCI_CLI_KEY_FILE:?path to your API private key}" PYTHONWARNINGS=ignore SUPPRESS_LABEL_WARNING=True
T=$OCI_CLI_TENANCY
BUCKET=${BUCKET:-a1-storage}
INSTANCE=${INSTANCE:?OCID của máy A1}
NS=$(oci os ns get --query data --raw-output)
echo "namespace=$NS"
oci os bucket get -bn "$BUCKET" --query 'data.name' --raw-output 2>/dev/null \
  || oci os bucket create -c "$T" --name "$BUCKET" --public-access-type NoPublicAccess --storage-tier Standard \
       --query 'data.{name:name,tier:"storage-tier",public:"public-access-type"}'
DG=$(oci iam dynamic-group list --name a1-main-dg --query 'data[0].id' --raw-output 2>/dev/null || true)
if [ -z "$DG" ] || [ "$DG" = null ]; then
  oci iam dynamic-group create --name a1-main-dg --description "May a1-main" \
    --matching-rule "instance.id = '$INSTANCE'" --query 'data.{name:name,rule:"matching-rule"}'
fi
STMTS='["allow dynamic-group a1-main-dg to read buckets in tenancy where target.bucket.name='"'$BUCKET'"'",
 "allow dynamic-group a1-main-dg to manage objects in tenancy where target.bucket.name='"'$BUCKET'"'"]'
PID=$(oci iam policy list -c "$T" --name a1-main-objstore --query 'data[0].id' --raw-output 2>/dev/null || true)
if [ -n "$PID" ] && [ "$PID" != null ]; then
  oci iam policy update --policy-id "$PID" --statements "$STMTS" --version-date "" --force --query 'data.statements'
else
  oci iam policy create -c "$T" --name a1-main-objstore --description "a1-main doc ghi bucket $BUCKET" --statements "$STMTS" --query 'data.statements'
fi
