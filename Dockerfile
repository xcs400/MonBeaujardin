FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    QROP_CONFIG=/data/config.json \
    QROP_BACKUP_DIR=/data/backups \
    QROP_IMPORT_DIR=/data/imports \
    QROP_IMAGE_DIR=/data/illustrations_potager \
    QROP_VARIETY_MAPPING=/data/variety_images.json \
    QROP_RNM_MAP=/data/rnm_mapping.json \
    QROP_RNM_CACHE=/data/rnm_cache

RUN apt-get update \
    && apt-get install -y --no-install-recommends gosu \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd --system --gid 999 app \
    && useradd --system --uid 999 --gid app --home-dir /opt/qrop app \
    && mkdir -p /opt/qrop /data

WORKDIR /opt/qrop

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Tous les modules Python (les test_*.py et conftest.py sont exclus par .dockerignore) :
# plus besoin de modifier cette ligne à chaque nouveau fichier .py.
COPY --chown=app:app *.py variety_images.json rnm_mapping.json qrop.db /opt/qrop/
COPY --chown=app:app illustrations_potager/ /opt/qrop/illustrations_potager/
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh

RUN chmod +x /usr/local/bin/docker-entrypoint.sh \
    && chown app:app /data

EXPOSE 8080

ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
CMD ["python", "/opt/qrop/main.py", "--lan", "--no-browser"]
