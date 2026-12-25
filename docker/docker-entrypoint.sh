#!/bin/sh
set -eu

if [ ! -f /data/dbgarden.db ]; then
    cp /opt/dbgarden/data/dbgarden.db /data/dbgarden.db
    chown app:app /data/dbgarden.db
fi

if [ ! -f /data/config.json ]; then
    printf '{"db_path":"/data/dbgarden.db"}\n' > /data/config.json
    chown app:app /data/config.json
fi

for file in variety_images.json rnm_mapping.json plants_de_reference.json; do
    if [ ! -f "/data/$file" ]; then
        # Ancien nom du fichier de référence (préfixe « calendrier_ ») : le reprendre tel quel
        for old in /data/calendrier_*.json; do
            [ -f "$old" ] || continue
            mv "$old" "/data/$file"
            break
        done
    fi
    if [ ! -f "/data/$file" ]; then
        seed_file="/opt/dbgarden/data/$file"
        if [ -f "/legacy-source/$file" ]; then
            seed_file="/legacy-source/$file"
        fi
        cp "$seed_file" "/data/$file"
    fi
    chown app:app "/data/$file"
done

mkdir -p /data/backups /data/illustrations_potager /data/rnm_cache /data/imports
cp -an /opt/dbgarden/data/illustrations_potager/. /data/illustrations_potager/
chown app:app /data /data/backups /data/illustrations_potager /data/rnm_cache /data/imports

exec gosu app "$@"
