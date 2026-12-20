#!/bin/bash
# Open inbound TCP ports (default 80 443) on the default Security List of free-vcn, keeping existing rules.
# Run: OCI_CLI_KEY_FILE=~/.oci/key.pem ./open-ports.sh [port...]
# Remember to also open iptables inside Ubuntu (see end of file).
set -euo pipefail
cd "$(dirname "$0")"; source ./env.sh
export OCI_CLI_KEY_FILE="${OCI_CLI_KEY_FILE:?path to your API private key}" PYTHONWARNINGS=ignore SUPPRESS_LABEL_WARNING=True
PORTS="${*:-80 443}"
VCN=$(oci network vcn list -c "$OCI_CLI_TENANCY" --display-name free-vcn --query 'data[0].id' --raw-output)
SL=$(oci network vcn get --vcn-id "$VCN" --query 'data."default-security-list-id"' --raw-output)
RULES=$(oci network security-list get --security-list-id "$SL" --query 'data."ingress-security-rules"' | PORTS="$PORTS" python3 -c '
import sys, json, os
def camel(s):
    p = s.split("-"); return p[0] + "".join(x.title() for x in p[1:])
def conv(d):
    return {camel(a): (conv(v) if isinstance(v, dict) else v) for a, v in d.items() if v is not None}
rules = [conv(x) for x in json.load(sys.stdin)]
have = {((x.get("tcpOptions") or {}).get("destinationPortRange") or {}).get("min")
        for x in rules if x.get("protocol") == "6" and x.get("source") == "0.0.0.0/0"}
for p in map(int, os.environ["PORTS"].split()):
    if p not in have:
        rules.append({"protocol": "6", "source": "0.0.0.0/0", "sourceType": "CIDR_BLOCK", "isStateless": False,
                      "tcpOptions": {"destinationPortRange": {"min": p, "max": p}}})
print(json.dumps(rules))')
oci network security-list update --security-list-id "$SL" --ingress-security-rules "$RULES" --force \
  --query 'data."ingress-security-rules"[].{proto:protocol,src:source,port:"tcp-options"."destination-port-range".min}' --output table
# Inside Ubuntu: sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport <port> -j ACCEPT && sudo netfilter-persistent save
