#!/usr/bin/env bash
set -euo pipefail
umask 077

repository="$HOME/ml-prediction-service"
image_repository="ghcr.io/mrak2n/ml-prediction-service/ml-app"
read -r action commit digest registry_user extra <<< "${SSH_ORIGINAL_COMMAND:-}"
if [[ "$action" != deploy || ! "$commit" =~ ^[0-9a-f]{40}$ ||
    ! "$digest" =~ ^sha256:[0-9a-f]{64}$ ||
    ! "$registry_user" =~ ^[A-Za-z0-9_-]+$ || -n "$extra" ]]; then
    echo "Expected: deploy <commit SHA> <SHA256 digest> <registry user>" >&2
    exit 2
fi
read -r registry_token
if [[ -z "$registry_token" ]]; then
    echo "No registry token received" >&2
    exit 2
fi

lock_dir="$HOME/.local/state/ml-prediction-service"
mkdir -p "$lock_dir"
exec 9>"$lock_dir/deploy.lock"
flock -w 120 9

cd "$repository"
git fetch --no-tags https://github.com/mrak2n/ml-prediction-service.git main
if [[ "$(git rev-parse FETCH_HEAD)" != "$commit" ]]; then
    echo "GitHub main advanced before deployment of $commit" >&2
    exit 1
fi
git merge --ff-only "$commit"

export DOCKER_CONFIG
DOCKER_CONFIG=$(mktemp -d)
cleanup_registry_credentials() {
    docker logout ghcr.io >/dev/null 2>&1 || true
    if [[ -f "$DOCKER_CONFIG/config.json" ]]; then
        unlink "$DOCKER_CONFIG/config.json"
    fi
    rmdir "$DOCKER_CONFIG"
}
trap cleanup_registry_credentials EXIT
printf '%s\n' "$registry_token" |
    docker login ghcr.io --username "$registry_user" --password-stdin
unset registry_token

compose=(docker compose --project-name docker -f docker/docker-compose.deploy.yml)
previous_image=$(docker inspect ml-app --format '{{.Config.Image}}' 2>/dev/null || true)
export APP_IMAGE="$image_repository@$digest"
"${compose[@]}" pull

image_revision=$(docker image inspect "$APP_IMAGE" \
    --format '{{index .Config.Labels "org.opencontainers.image.revision"}}')
if [[ "$image_revision" != "$commit" ]]; then
    echo "Image revision $image_revision does not match $commit" >&2
    exit 1
fi

if ! "${compose[@]}" up -d --no-build --wait --wait-timeout 75; then
    if [[ -n "$previous_image" && "$previous_image" != "$APP_IMAGE" ]]; then
        echo "Deployment failed. Restoring $previous_image." >&2
        APP_IMAGE="$previous_image" "${compose[@]}" up -d --no-build --pull never --wait --wait-timeout 75
    fi
    exit 1
fi

docker inspect ml-app --format 'Running {{.Config.Image}} ({{.State.Health.Status}})'
curl --fail --silent --show-error --max-time 5 http://127.0.0.1:5000/health
echo "Deployed commit $commit"
