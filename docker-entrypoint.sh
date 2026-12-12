#!/bin/sh
set -eu

if [ ! -f /source/main.py ]; then
    cp -a /opt/qrop/. /source/
    chown app:app /source
fi

if [ ! -f /data/qrop.db ]; then
    cp /opt/qrop/qrop.db /data/qrop.db
    chown app:app /data/qrop.db
fi

if [ ! -f /data/config.json ]; then
    printf '{"db_path":"/data/qrop.db"}\n' > /data/config.json
    chown app:app /data/config.json
fi

mkdir -p /data/backups /data/illustrations_potager
cp -an /opt/qrop/illustrations_potager/. /data/illustrations_potager/
chown app:app /data /data/backups /data/illustrations_potager

exec gosu app "$@"
