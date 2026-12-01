#!/usr/bin/env bash
# Appends one line to the user-count log for the previous UTC hour:
#
#   2026-12-01T13:00Z 42
#
# i.e. the hour's start and how many distinct client IPs (`request.remote_ip`
# in Caddy's JSON access log) the edge proxy served on the production hostname
# during it. Loopback is excluded, so the deploy's own health probes do not
# count. A unique IP is not quite a unique person — a shared network is one IP,
# a phone hopping networks is several — and bots are included.
#
# Run hourly as root by /etc/cron.d/fretbook-user-count, which
# .github/workflows/deploy.yml installs on every deploy:
#
#   count-unique-ips.sh <prod domain>
#
# Reads `docker logs`, so it only sees what the edge container has logged since
# it was last *created*; a restart keeps the logs, a recreate does not.
set -euo pipefail

domain="${1:?usage: count-unique-ips.sh <prod domain>}"
log="${USER_COUNT_LOG:-/var/log/fretbook/user-count.log}"
container="${EDGE_CONTAINER:-fretbook-edge}"

# Exact hour boundaries rather than "the last 60 minutes", so each hour is
# counted once however late cron fires. Unix seconds, which both GNU date and
# `docker logs --since/--until` take directly.
end=$(( $(date -u +%s) / 3600 * 3600 ))
start=$(( end - 3600 ))
label="$(date -u -d "@${start}" +%Y-%m-%dT%H:00Z)"

# Captured before parsing so a docker failure (container gone, daemon down)
# leaves a visible "error" row instead of a silent gap or a false 0. 2>&1
# because Caddy writes some of its logs to stderr.
if ! raw="$(docker logs --since "${start}" --until "${end}" "${container}" 2>&1)"; then
  echo "${label} error" >> "${log}"
  echo "docker logs failed for ${container}: ${raw}" >&2
  exit 1
fi

# fromjson? skips the non-JSON lines (Caddy's startup banner, the dev site if
# it ever logs in console format) instead of aborting on them.
count="$(printf '%s\n' "${raw}" | jq -rR --arg host "${domain}" '
  fromjson?
  | select((.logger // "") | startswith("http.log.access"))
  | select(.request.host == $host)
  | .request.remote_ip
  | select(test("^(127\\.|::1$)") | not)
' | sort -u | wc -l | tr -d ' ')"

echo "${label} ${count}" >> "${log}"
