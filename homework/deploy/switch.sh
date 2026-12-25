#!/bin/bash
# Host operator only. Select a pre-verified candidate or a previous full code directory.
set -euo pipefail
exec 9>/run/homework-release.lock
flock -n 9
base=/opt/homework-releases
live=/opt/homework-bot
name=${1:?release SHA or backup identifier}
[[ "$name" =~ ^([a-f0-9]{40}|backup-[0-9]+)$ ]]
next="$base/$name"
test -d "$next" && test ! -L "$next" || exit 2
(cd "$next" && sha256sum -c SHA256SUMS >/dev/null)
if [[ "$name" != backup-* ]]; then
  test "$(cat "$next/REVISION")" = "$name"
fi
relay=0
cmp -s "$live/bridge.py" "$next/bridge.py" || relay=1
if test -f "$next/REVISION"; then
  bash "$next/service.sh" test
fi
backup="$base/backup-$(date +%s)"
test ! -e "$backup"
pending=$(find /var/lib/homework-bot/{inbox,out} -name '*.json' -print -quit)
if [[ -n "$pending" ]]; then echo 'pending messages' >&2; exit 3; fi
if test -f "$live/SHA256SUMS"; then
  (cd "$live" && sha256sum -c SHA256SUMS >/dev/null)
fi
test ! -e "$backup.previous"
printf 'backup=%s\n' "$backup"
ready() {
  local attempt
  for attempt in {1..30}; do
    if systemctl is-active --quiet homework-agent && systemctl is-active --quiet homework-relay &&
       docker exec homework-agent python -c 'import worker as w; assert w.available()' 2>/dev/null; then
      return 0
    fi
    sleep 1
  done
  echo 'worker did not become ready' >&2
  return 1
}
restore() {
  trap - ERR
  if ((relay)); then systemctl stop homework-relay; fi
  systemctl stop homework-agent
  if test -d "$live"; then mv "$live" "$base/failed-$(date +%s)"; fi
  cp -a "$backup" "$live"
  systemctl start homework-agent
  ready
  echo 'restored previous version' >&2
  exit 1
}
if ((relay)); then
  systemctl stop homework-relay
  trap 'systemctl start homework-relay' EXIT
  pending=$(find /var/lib/homework-bot/{inbox,out} -name '*.json' -print -quit)
  if [[ -n "$pending" ]]; then exit 3; fi
fi
systemctl stop homework-agent
if ! mv "$live" "$backup"; then systemctl start homework-agent; exit 1; fi
trap restore ERR
if ! test -f "$backup/SHA256SUMS"; then
  (cd "$backup"; sha256sum *.py *.sh *.md > SHA256SUMS)
fi
cp -a "$next" "$live"
systemctl start homework-agent
ready
(cd "$live" && sha256sum -c SHA256SUMS >/dev/null)
trap - ERR
printf '%s %s backup=%s service=ok\n' "$(date -u +%FT%TZ)" "$name" "$backup" >> "$base/releases.log"
