#!/bin/bash
# Restore every Hestia user (except admin) from its newest backup in /backup. Run on the Docker host.
H="docker exec hestiacp"
log(){ echo "$(date '+%T') $*"; }
until [ "$(docker inspect hestiacp --format '{{.State.Health.Status}}')" = healthy ]; do sleep 10; done
log "hestia healthy"
for u in $($H bash -c 'ls /backup/*.tar | xargs -n1 basename | cut -d. -f1 | sort -u'); do
  [ "$u" = admin ] && continue
  f=$($H bash -c "ls -t /backup/$u.*.tar | head -1 | xargs basename")
  log "restore $u from $f"
  $H bash -c "export HESTIA=/usr/local/hestia; \$HESTIA/bin/v-restore-user $u $f" >/tmp/hestia-restore-$u.log 2>&1
  log "  exit=$? $(tail -1 /tmp/hestia-restore-$u.log | cut -c1-140)"
done
log "== result"
$H bash -c 'export HESTIA=/usr/local/hestia; export PATH=$PATH:$HESTIA/bin; for u in $(v-list-users plain | cut -f1); do echo "-- $u web=$(v-list-web-domains $u plain | wc -l) db=$(v-list-databases $u plain | wc -l) mail=$(v-list-mail-domains $u plain | wc -l) cron=$(v-list-cron-jobs $u plain | wc -l)"; done'
log HESTIA-RESTORE-DONE
