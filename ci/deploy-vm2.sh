#!/usr/bin/env bash
set -euo pipefail
umask 077

repository="$HOME/ml-prediction-service"
image_namespace="ghcr.io/mrak2n/ml-prediction-service"
read -r action commit digest logger_digest registry_user extra <<< "${SSH_ORIGINAL_COMMAND:-}"
if [[ "$action" != deploy || ! "$commit" =~ ^[0-9a-f]{40}$ ||
    ! "$digest" =~ ^sha256:[0-9a-f]{64}$ || ! "$logger_digest" =~ ^sha256:[0-9a-f]{64}$ ||
    ! "$registry_user" =~ ^[A-Za-z0-9_-]+$ || -n "$extra" ]]; then
    echo "Expected: deploy <commit SHA> <prediction digest> <logger digest> <registry user>" >&2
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
previous_image=$(docker inspect prediction-service --format '{{.Config.Image}}' 2>/dev/null || true)
previous_logger=$(docker inspect logger-service --format '{{.Config.Image}}' 2>/dev/null || true)
export APP_IMAGE="$image_namespace/ml-app@$digest"
export LOGGER_IMAGE="$image_namespace/logger-service@$logger_digest"
"${compose[@]}" pull

for image in "$APP_IMAGE" "$LOGGER_IMAGE"; do
    image_revision=$(docker image inspect "$image" \
        --format '{{index .Config.Labels "org.opencontainers.image.revision"}}')
    if [[ "$image_revision" != "$commit" ]]; then
        echo "Image revision $image_revision does not match $commit for $image" >&2
        exit 1
    fi
done

if ! "${compose[@]}" up -d --no-build --wait --wait-timeout 90; then
    if [[ -n "$previous_image" && -n "$previous_logger" ]]; then
        echo "Deployment failed. Restoring the previous image pair." >&2
        APP_IMAGE="$previous_image" LOGGER_IMAGE="$previous_logger" \
            "${compose[@]}" up -d --no-build --pull never --wait --wait-timeout 90
    fi
    exit 1
fi

"${compose[@]}" exec -T prometheus promtool check config /etc/prometheus/lab/prometheus.yml
"${compose[@]}" kill -s HUP prometheus
docker inspect prediction-service logger-service \
    --format 'Running {{.Name}} {{.Config.Image}} ({{.State.Health.Status}})'
curl --fail --silent --show-error --max-time 5 http://127.0.0.1:5000/health
"${compose[@]}" exec -T logger-service python -c \
    'import urllib.request; print(urllib.request.urlopen("http://127.0.0.1:5001/health",timeout=3).read().decode())'
echo "Deployed commit $commit"
