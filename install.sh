#!/bin/sh
set -eu
cd "$(dirname "$0")"
name=${1:-corkboard-local}
port=${2:-8100}
case "$name" in corkboard-?*) ;; *) exit 2;; esac
case "$name" in *[!a-zA-Z0-9_-]*) exit 2;; esac
case "$port" in ''|*[!0-9]*) exit 2;; esac
test "$port" -ge 1024 && test "$port" -le 65535 || exit 2
sha256sum -c joinery.sha256
docker info >/dev/null
if docker volume inspect "$name" >/dev/null 2>&1 || docker inspect "$name" >/dev/null 2>&1; then
  echo "Name already in use. Restart the existing container or choose a fresh name." >&2
  exit 1
fi
set --
if test -n "${CORK_BUILD_CA:-}"; then set -- --secret "id=ca,src=$CORK_BUILD_CA"; fi
image=$(docker build "$@" -q .)
owner=$(cat /proc/sys/kernel/random/uuid)
docker volume create --label "corkboard=$owner" "$name"
test "$(docker volume inspect --format '{{index .Labels "corkboard"}}' "$name")" = "$owner"
docker run -d --name "$name" --cap-drop ALL --security-opt no-new-privileges --read-only --tmpfs /tmp:rw,noexec,nosuid,size=1152m -v "$name:/data" -p "127.0.0.1:$port:8100" -e "CORK_MCP=${CORK_MCP:-0}" -e "CORK_ORIGIN=http://127.0.0.1:$port" "$image"
for attempt in $(seq 1 60); do
  if curl -fs "http://127.0.0.1:$port/ready" >/dev/null; then
    echo "Open http://127.0.0.1:$port and privately read /data/catalog/setup inside $name."
    echo "Image $image"
    exit 0
  fi
  sleep 1
done
echo "Readiness failed. Inspect $name logs." >&2
exit 1
