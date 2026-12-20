#!/bin/bash
# Try to create machine a1-main-new (4 OCPU / 24 GB, clean Ubuntu 24.04, 150 GB disk), every GAP seconds.
# (Oracle blocked a clone of the 200 GB disk because of the storage limit; a 150 GB disk works — tested 12 Dec 2026.)
# Stops when: a machine is obtained; or a1-main has been resized to 4/24 in place (quota blocks a new machine); or an unexpected error occurs.
# Run: GAP=45 OCI_CLI_KEY_FILE=~/.oci/key.pem ./launch-new.sh
cd "$(dirname "$0")"; source ./env.sh
export OCI_CLI_KEY_FILE="${OCI_CLI_KEY_FILE:?path to your API private key}" PYTHONWARNINGS=ignore SUPPRESS_LABEL_WARNING=True
T=$OCI_CLI_TENANCY; GAP=${GAP:-45}; NEW=a1-main-new
say(){ echo "$(date '+%F %T') $*"; }
OLD=$(oci compute instance list -c $T --display-name "$A1_NAME" --lifecycle-state RUNNING --query 'data[0].id' --raw-output)
AD=$(oci compute instance get --instance-id $OLD --query 'data."availability-domain"' --raw-output)
SUBNET=$(oci compute instance list-vnics --instance-id $OLD --query 'data[0]."subnet-id"' --raw-output)
IMAGE=$(oci compute image list -c $T --operating-system "Canonical Ubuntu" --operating-system-version "24.04" \
        --shape VM.Standard.A1.Flex --sort-by TIMECREATED --sort-order DESC --query 'data[0].id' --raw-output)
[ -n "$IMAGE" ] && [ "$IMAGE" != null ] || { say "Ubuntu 24.04 aarch64 image not found"; exit 1; }
existing(){ oci compute instance list -c $T --display-name $NEW --query 'data[?"lifecycle-state"!=`TERMINATED` && "lifecycle-state"!=`TERMINATING`]|[0].id' --raw-output 2>/dev/null; }
ocpu_old(){ oci compute instance get --instance-id $OLD --query 'data."shape-config".ocpus' --raw-output 2>/dev/null | cut -d. -f1; }
n=0; qe=0; say "starting, trying every ${GAP}s"
while :; do
  n=$((n+1))
  E=$(existing); [ -n "$E" ] && [ "$E" != null ] && break
  OUT=$(oci compute instance launch --no-retry -c $T --availability-domain "$AD" --shape VM.Standard.A1.Flex \
        --shape-config '{"ocpus":4,"memoryInGBs":24}' --image-id "$IMAGE" --boot-volume-size-in-gbs ${NEW_DISK_GB:-150} --subnet-id "$SUBNET" \
        --ssh-authorized-keys-file "$SSH_PUBKEY" \
        --assign-public-ip true --display-name $NEW 2>&1) && break
  MSG=$(echo "$OUT" | grep -m1 '"message"' | cut -c1-160); [ -n "$MSG" ] || MSG=$(echo "$OUT" | tail -1 | cut -c1-160)
  [ $((n % 20)) = 1 ] && say "attempt $n: $MSG"
  if echo "$OUT" | grep -Eqi 'QuotaExceeded|LimitExceeded|quota'; then
    [ "$(ocpu_old)" -ge 4 ] 2>/dev/null && { say "a1-main already resized to 4 OCPU in place — no new machine needed, stopping"; exit 3; }
    : # quota is temporarily held while the in-place resize loop runs concurrently — retry
  elif ! echo "$OUT" | grep -Eqi 'capacity|TooManyRequests|InternalError|timed out|timeout|clock skew'; then
    say "unexpected error on attempt $n: $MSG — stopping"; exit 1
  fi
  echo "$OUT" | grep -qi TooManyRequests && sleep 120
  sleep $GAP
done
say "GOT MACHINE $NEW on attempt $n — waiting for RUNNING"
sleep 20; E=$(existing)
oci compute instance get --instance-id "$E" --query 'data."lifecycle-state"' --raw-output
for i in $(seq 1 20); do
  S=$(oci compute instance get --instance-id "$E" --query 'data."lifecycle-state"' --raw-output); [ "$S" = RUNNING ] && break; sleep 15
done
IP=$(oci compute instance list-vnics --instance-id "$E" --query 'data[0]."public-ip"' --raw-output)
say "state $S, temporary IP $IP"
osascript -e "display notification \"a1-main-new 4/24 created, temporary IP $IP\" with title \"Oracle A1\"" 2>/dev/null
exit 0
