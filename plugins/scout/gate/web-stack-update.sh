#!/usr/bin/env bash
# PreToolUse hook on SearXNG, Crawl4AI and Neko tools: at most once a day, update scout's
# stack (stack/compose.yaml) when an image it names is not the one here: a new pin for SearXNG or
# Crawl4AI, or a newer Neko base. The update itself runs in the background, so the call goes on
# at once.
# Portable to macOS: no GNU stat, flock, timeout or date -I.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
STACK_ENV="$HOME/.config/scout/stack.env"
COMPOSE=(docker compose --project-name scout --env-file "$STACK_ENV" -f "$HERE/../stack/compose.yaml")
STATE="$HOME/.cache/web-stack"
STAMP="$STATE/update-checked"
LOCK="$STATE/update.lock.d"
LOG="$STATE/update.log"
mkdir -p "$STATE"
cat >/dev/null  # drain the hook's stdin JSON
[[ -f "$STACK_ENV" ]] || exit 0  # scout setup has not run
own_folder=$(sed -n 's/^SCOUT_COMPOSE_DIR=//p' "$STACK_ENV")  # a stack the user runs themselves
[[ -n "$own_folder" ]] && COMPOSE=(docker compose --project-directory "$own_folder")

[[ -n "$(find "$STAMP" -mmin -1440 2>/dev/null)" ]] && exit 0
mkdir "$LOCK" 2>/dev/null || { [[ -n "$(find "$LOCK" -mmin +30 2>/dev/null)" ]] && rmdir "$LOCK"; exit 0; }
trap 'rmdir "$LOCK"' EXIT
touch "$STAMP"
neko_base=$(sed -n 's/^SCOUT_NEKO_BASE=//p' "$STACK_ENV")
# From the compose file, so a pin there, or in the user's own folder, is never pulled past.
named_images=$("${COMPOSE[@]}" config --images 2>/dev/null | grep -E '^(docker\.io/)?(searxng/searxng|unclecode/crawl4ai)([:@]|$)')
# shellcheck disable=SC2206  # one image per word
IMAGES=($named_images "${neko_base:-ghcr.io/m1k1o/neko/google-chrome:latest}")
with_timeout() { perl -e 'alarm shift; exec @ARGV' "$@"; }

# One canary search a day: name any engine that answers with off-topic or dead results.
health=$(curl -s -m 20 "http://127.0.0.1:8888/search?q=$("$HERE/run" "$HERE/searxng_health.py" --query)&format=json" | "$HERE/run" "$HERE/searxng_health.py")
[[ -n "$health" ]] && health=" SearXNG engine check: ${health}. Run 'scout doctor'."
say() { [[ -n "$1" ]] && echo "{\"systemMessage\": \"${1# }\"}"; exit 0; }

changed=()
for image in "${IMAGES[@]}"; do
  remote=$(with_timeout 20 docker buildx imagetools inspect "$image" --format '{{.Manifest.Digest}}' 2>/dev/null) || continue
  local_digests=$(docker image inspect "$image" --format '{{join .RepoDigests " "}}' 2>/dev/null)
  [[ -n "$remote" && "$local_digests" != *"$remote"* ]] && changed+=("${image%%:*}")
done
[[ ${#changed[@]} -eq 0 ]] && say "$health"

echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) newer upstream: ${changed[*]}; updating" >>"$LOG"
trap - EXIT  # the background update below releases the lock
(
trap 'rmdir "$LOCK"' EXIT
before=$(docker ps --format '{{.Names}} {{.ID}}' | sort)
# Pull every image, Neko's base included: a build alone leaves the base untagged, so the
# digest check above would see it as new every day.
if (for image in "${IMAGES[@]}"; do docker pull -q "$image" || exit 1; done \
    && "${COMPOSE[@]}" build -q && "${COMPOSE[@]}" up -d) >>"$LOG" 2>&1; then
  [[ "$(docker ps --format '{{.Names}} {{.ID}}' | sort)" != "$before" ]] && echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) updated and restarted" >>"$LOG"
else
  rm -f "$STAMP"  # retry on the next web call
  echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) update failed; still on the old images" >>"$LOG"
fi
) </dev/null >/dev/null 2>&1 &
reconnect=""
[[ " ${changed[*]} " == *" unclecode/crawl4ai "* ]] && reconnect=" When Crawl4AI restarts, this session's crawl4ai MCP link goes stale: run /mcp and reconnect crawl4ai."
echo "{\"systemMessage\": \"Newer web stack images (${changed[*]}): updating in the background for the next few minutes; a container may restart under a call.${reconnect}${health} Log: ~/.cache/web-stack/update.log\"}"
exit 0
