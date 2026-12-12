#!/bin/sh
set -eu

if [ ! -f /data/qrop.db ]; then
    cp /opt/qrop/qrop.db /data/qrop.db
    chown app:app /data/qrop.db
fi

if [ ! -f /data/config.json ]; then
    printf '{"db_path":"/data/qrop.db"}\n' > /data/config.json
    chown app:app /data/config.json
fi

for file in variety_images.json rnm_mapping.json; do
    if [ ! -f "/data/$file" ]; then
        seed_file="/opt/qrop/$file"
        if [ -f "/legacy-source/$file" ]; then
            seed_file="/legacy-source/$file"
        fi
        cp "$seed_file" "/data/$file"
        chown app:app "/data/$file"
    fi
done

mkdir -p /data/backups /data/illustrations_potager /data/rnm_cache /data/imports
cp -an /opt/qrop/illustrations_potager/. /data/illustrations_potager/
chown app:app /data /data/backups /data/illustrations_potager /data/rnm_cache /data/imports

exec gosu app "$@"
