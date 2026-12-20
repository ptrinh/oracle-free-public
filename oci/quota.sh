#!/bin/bash
# Prevent billing: A1 capped at 4 OCPU / 24 GB (chosen as a trial on 8 Dec 2026; the docs say free is 2 OCPU / 12 GB, PAYG may get 4/24 — unverified), 2 AMD Micro machines, 200 GB disk.
# Run: OCI_CLI_KEY_FILE=~/.oci/key.pem ./quota.sh
set -euo pipefail
cd "$(dirname "$0")"; source ./${OCI_ENV:-env.sh}
export OCI_CLI_KEY_FILE="${OCI_CLI_KEY_FILE:?path to your API private key}" PYTHONWARNINGS=ignore SUPPRESS_LABEL_WARNING=True
T=$OCI_CLI_TENANCY
STMTS='[
 "zero compute-core quotas in tenancy",
 "set compute-core quota standard-a1-core-count to ${Q_OCPU:-4} in tenancy",
 "set compute-core quota standard-a1-core-regional-count to ${Q_OCPU:-4} in tenancy",
 "set compute-core quota standard-e2-micro-core-count to 2 in tenancy",
 "zero compute-memory quotas in tenancy",
 "set compute-memory quota standard-a1-memory-count to ${Q_MEM:-24} in tenancy",
 "set compute-memory quota standard-a1-memory-regional-count to ${Q_MEM:-24} in tenancy",
 "set block-storage quota total-storage-gb to ${Q_DISK:-200} in tenancy",
 "set block-storage quota backup-count to 5 in tenancy",
 "set object-storage quota storage-bytes to 20000000000 in tenancy"
]'
# Replace the defaults 4/24/200 with Q_OCPU/Q_MEM/Q_DISK when set (used to raise the quota temporarily)
STMTS=${STMTS//'${Q_OCPU:-4}'/${Q_OCPU:-4}}; STMTS=${STMTS//'${Q_MEM:-24}'/${Q_MEM:-24}}; STMTS=${STMTS//'${Q_DISK:-200}'/${Q_DISK:-200}}
ID=$(oci limits quota list -c $T --name free-only --query 'data[0].id' --raw-output 2>/dev/null || true)
if [ -n "$ID" ] && [ "$ID" != null ]; then
  oci limits quota update --quota-id "$ID" --statements "$STMTS" --force --query 'data.statements'
else
  oci limits quota create -c $T --name free-only --description "Always Free only" --statements "$STMTS" --query 'data.statements'
fi
