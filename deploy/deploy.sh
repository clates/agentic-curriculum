#!/usr/bin/env bash
# Server-side deploy script, installed root-owned at /usr/local/sbin/curriculum-deploy.sh
# (a directory the deploy user cannot write to).
#
# This is the ONLY thing the CI key may run: authorized_keys pins it with
#   command="/usr/local/sbin/curriculum-deploy.sh",restrict ssh-ed25519 AAAA... ci-deploy
# The only accepted request is a release SHA, one space and a SHA-256 manifest digest.
# The operator installs the command and manifest separately from application releases.
# See docs/how-to/upgrade-deployment.md.
set -euo pipefail

APP_DIR=/srv/curriculum
IMAGE_REPO=chrislates/agentic-curriculum
MANIFEST=/etc/curriculum/docker-compose.yml

request=""
if [[ -n "${SSH_ORIGINAL_COMMAND+x}" ]]; then
  request="$SSH_ORIGINAL_COMMAND"
elif [[ $# -eq 2 ]]; then
  request="$1 $2"
fi
if [[ ! "$request" =~ ^([0-9a-f]{40})\ ([0-9a-f]{64})$ ]]; then
  echo "refusing: expected a commit SHA and manifest SHA-256" >&2
  exit 2
fi
SHA="${BASH_REMATCH[1]}"
EXPECTED="${BASH_REMATCH[2]}"

cd "$APP_DIR"
exec 9>.deploy.lock
flock -n 9 || { echo "another deploy is running" >&2; exit 3; }

PREV="$(cat current_sha 2>/dev/null || true)"
echo "deploying $SHA (previous: ${PREV:-none})"

# A release SHA selects an image only. Older releases included the proxy in their
# Compose files, so even rollback must use the operator-installed app manifest.
[[ -r "$MANIFEST" ]] || { echo "missing $MANIFEST" >&2; exit 1; }
installed=$(sha256sum "$MANIFEST")
if [[ "${installed%% *}" != "$EXPECTED" ]]; then
  echo "manifest mismatch. Verify the reviewed application manifest before retrying" >&2
  exit 1
fi
if [[ -n "$PREV" && ! "$PREV" =~ ^[0-9a-f]{40}$ ]]; then
  echo "invalid current_sha" >&2
  exit 1
fi
unset IMAGE
compose() {
  docker compose --project-directory "$APP_DIR" -p curriculum --env-file .deploy.env -f "$MANIFEST" "$@"
}
select_image() {
  printf 'IMAGE=%s:%s\n' "$IMAGE_REPO" "$1" > .deploy.env.new
  mv .deploy.env.new .deploy.env
}
healthy() {
  for _ in $(seq 1 30); do
    if curl -fsS --max-time 5 -o /dev/null http://127.0.0.1:3000/api/health; then return 0; fi
    sleep 4
  done
  return 1
}

select_image "$SHA"
if ! compose pull app worker; then
  if [[ -n "$PREV" ]]; then select_image "$PREV"; fi
  exit 1
fi
if compose up -d app worker && healthy; then
  echo "$SHA" > current_sha.new
  mv current_sha.new current_sha
  # Limit cleanup to this application and keep the previous release available.
  docker images --format '{{.Repository}}:{{.Tag}}' "$IMAGE_REPO" \
    | grep -Fxv -e "$IMAGE_REPO:$SHA" -e "$IMAGE_REPO:$PREV" \
    | xargs -r docker rmi >/dev/null 2>&1 || true
  echo "deploy ok: $SHA"
  exit 0
fi

echo "startup or health check failed for $SHA" >&2
echo "Review application logs on the host" >&2
if [[ -n "$PREV" ]]; then
  echo "rolling back to $PREV" >&2
  select_image "$PREV"
  if ! compose up -d app worker || ! healthy; then
    echo "rollback failed for $PREV" >&2
  fi
fi
exit 1
