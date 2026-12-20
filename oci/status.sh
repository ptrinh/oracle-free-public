#!/bin/bash
# Summary of the resources in use and the tenancy's actual cost.
cd "$(dirname "$0")"; source ./env.sh
export OCI_CLI_KEY_FILE="${OCI_CLI_KEY_FILE:?path to your API private key}" PYTHONWARNINGS=ignore SUPPRESS_LABEL_WARNING=True
T=$OCI_CLI_TENANCY; AD=${A1_AD:?set A1_AD in env.sh}
echo "== instances"; oci compute instance list -c $T --query 'data[?"lifecycle-state"!=`TERMINATED`].{n:"display-name",s:"lifecycle-state",shape:shape,ocpu:"shape-config".ocpus,gb:"shape-config"."memory-in-gbs"}' --output table
echo "== boot/block volumes"; oci bv boot-volume list -c $T --availability-domain $AD --query 'data[].{n:"display-name",gb:"size-in-gbs",s:"lifecycle-state"}' --output table; oci bv volume list -c $T --query 'data[].{n:"display-name",gb:"size-in-gbs"}' --output table
echo "== backups"; oci bv boot-volume-backup list -c $T --query 'data[].{n:"display-name",s:"lifecycle-state",type:type,gb:"unique-size-in-gbs"}' --output table
echo "== public ips"; oci network public-ip list -c $T --scope REGION --lifetime RESERVED --query 'data[].{ip:"ip-address",s:"lifecycle-state"}' --output table
echo "== budget"; oci budgets budget budget list -c $T --query 'data[].{n:"display-name",amount:amount,actual:"actual-spend",forecast:"forecasted-spend",computed:"time-spend-computed"}' --output table
echo "== cost by service (this month)"
S=$(date -u +%Y-%m-01T00:00:00Z); E=$(date -u -v+1d +%Y-%m-%dT00:00:00Z 2>/dev/null || date -u -d tomorrow +%Y-%m-%dT00:00:00Z)
oci usage-api usage-summary request-summarized-usages --tenant-id $T --time-usage-started $S --time-usage-ended $E --granularity MONTHLY --query-type COST --group-by '["service","skuName"]' \
  --query 'data.items[].{svc:service,sku:"sku-name",cost:"computed-amount",qty:"computed-quantity",cur:currency}' --output table 2>&1 | tail -25
