#!/bin/bash
set -euo pipefail
umask 077

backup_dir=/var/backups/ml-predictions
exec 9>"$backup_dir/.lock"
flock -n 9
archive="$backup_dir/ml_predictions_$(date -u +%Y%m%dT%H%M%SZ).dump"
temporary=$(mktemp "$backup_dir/.dump.XXXXXX")
trap 'rm -f -- "$temporary"' EXIT
pg_dump --format=custom --dbname=ml_predictions --file="$temporary"
pg_restore --file=/dev/null "$temporary"
mv -- "$temporary" "$archive"
find "$backup_dir" -maxdepth 1 -type f -name 'ml_predictions_*.dump' -mtime +7 -delete
printf '%s\n' "$archive"
