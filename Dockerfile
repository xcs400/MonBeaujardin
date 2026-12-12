FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    QROP_CONFIG=/data/config.json \
QROP_BACKUP_DIR=/data/backups \
QROP_IMAGE_DIR=/data/illustrations_potager

RUN apt-get update \
    && apt-get install -y --no-install-recommends gosu \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd --system --gid 999 app \
    && useradd --system --uid 999 --gid app --home-dir /source app \
    && mkdir -p /opt/qrop /data /source

WORKDIR /source

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=app:app appstate.py config.py main.py qrop_db.py rnm.py store.py ui_kit.py \
    cumul.py marche.py parcel_logic.py plan_logic.py \
    views_analyses.py views_cumul.py views_parametres.py views_recoltes.py \
    views_plan.py views_parcellaire.py variety_images.py variety_images.json \
    rnm_mapping.json qrop.db /opt/qrop/
COPY --chown=app:app illustrations_potager/ /opt/qrop/illustrations_potager/
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh

RUN chmod +x /usr/local/bin/docker-entrypoint.sh \
    && chown app:app /data /source

EXPOSE 8080

ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
CMD ["python", "/source/main.py", "--lan", "--no-browser"]
