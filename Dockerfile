FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DBGARDEN_CONFIG=/data/config.json \
    DBGARDEN_BACKUP_DIR=/data/backups \
    DBGARDEN_IMPORT_DIR=/data/imports \
    DBGARDEN_IMAGE_DIR=/data/illustrations_potager \
    DBGARDEN_VARIETY_MAPPING=/data/variety_images.json \
    DBGARDEN_RNM_MAP=/data/rnm_mapping.json \
    DBGARDEN_RNM_CACHE=/data/rnm_cache \
    DBGARDEN_PLAN=/data/plan_parcelles.json

RUN apt-get update \
    && apt-get install -y --no-install-recommends gosu \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd --system --gid 999 app \
    && useradd --system --uid 999 --gid app --home-dir /opt/dbgarden app \
    && mkdir -p /opt/dbgarden /data

WORKDIR /opt/dbgarden

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Tous les modules Python (les test_*.py et conftest.py sont exclus par .dockerignore) :
# plus besoin de modifier cette ligne à chaque nouveau fichier .py.
COPY --chown=app:app *.py variety_images.json rnm_mapping.json plan_parcelles.json dbgarden.db /opt/dbgarden/
COPY --chown=app:app illustrations_potager/ /opt/dbgarden/illustrations_potager/
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh

RUN chmod +x /usr/local/bin/docker-entrypoint.sh \
    && chown app:app /data

EXPOSE 8080

ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
CMD ["python", "/opt/dbgarden/main.py", "--lan", "--no-browser"]
