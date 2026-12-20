#!/bin/bash
# Chặn tính tiền: A1 tối đa 4 OCPU / 24 GB (user chọn thử 08/12/2026; docs ghi free 2/12, PAYG có thể 4/24 — chưa xác minh), 2 máy AMD Micro, ổ 200 GB.
# Chạy: OCI_CLI_KEY_FILE=~/.oci/key.pem ./quota.sh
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
# Thay giá trị mặc định 4/24/200 bằng Q_OCPU/Q_MEM/Q_DISK nếu có (dùng khi tạm nâng quota)
STMTS=${STMTS//'${Q_OCPU:-4}'/${Q_OCPU:-4}}; STMTS=${STMTS//'${Q_MEM:-24}'/${Q_MEM:-24}}; STMTS=${STMTS//'${Q_DISK:-200}'/${Q_DISK:-200}}
ID=$(oci limits quota list -c $T --name free-only --query 'data[0].id' --raw-output 2>/dev/null || true)
if [ -n "$ID" ] && [ "$ID" != null ]; then
  oci limits quota update --quota-id "$ID" --statements "$STMTS" --force --query 'data.statements'
else
  oci limits quota create -c $T --name free-only --description "Chi cho phan Always Free" --statements "$STMTS" --query 'data.statements'
fi
