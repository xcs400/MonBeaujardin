FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DBGARDEN_CONFIG=/data/config.json \
    DBGARDEN_BACKUP_DIR=/data/backups \
    DBGARDEN_IMPORT_DIR=/data/imports \
    DBGARDEN_IMAGE_DIR=/data/illustrations_potager \
    DBGARDEN_VARIETY_MAPPING=/data/variety_images.json \
    DBGARDEN_RNM_MAP=/data/rnm_mapping.json \
    DBGARDEN_PLANTS_REFERENCE=/data/plants_de_reference.json \
    DBGARDEN_RNM_LAST=/data/rnm_derniere_recherche.json

RUN apt-get update \
    && apt-get install -y --no-install-recommends gosu sudo \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd --system --gid 999 app \
    && useradd --system --uid 999 --gid app --home-dir /opt/dbgarden app \
    && mkdir -p /opt/dbgarden /data \
    && echo "app ALL=(ALL) NOPASSWD:ALL" > /etc/sudoers.d/app \
    && chmod 0440 /etc/sudoers.d/app

WORKDIR /opt/dbgarden

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Code de l'application : le point d'entrée, le paquet monbeaujardin/ et les données livrées (data/ :
# base d'exemple, correspondances JSON, plants de référence, illustrations). Les tests, les anciennes
# applis Streamlit (legacy/), la documentation et les scripts sont exclus par .dockerignore.
COPY --chown=app:app main.py /opt/dbgarden/main.py
COPY --chown=app:app monbeaujardin/ /opt/dbgarden/monbeaujardin/
COPY --chown=app:app data/ /opt/dbgarden/data/
COPY docker/docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh

RUN chmod +x /usr/local/bin/docker-entrypoint.sh \
    && chown app:app /data

EXPOSE 8080

ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
CMD ["python", "/opt/dbgarden/main.py", "--lan", "--no-browser"]
