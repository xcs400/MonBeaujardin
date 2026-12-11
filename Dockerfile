FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    QROP_CONFIG=/data/config.json \
    QROP_BACKUP_DIR=/data/backups

WORKDIR /source

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY appstate.py config.py main.py qrop_db.py rnm.py store.py ui_kit.py ./
COPY views_parametres.py views_recoltes.py rnm_mapping.json qrop.db ./

RUN groupadd --system app \
    && useradd --system --gid app --home-dir /source app \
    && mkdir -p /data \
    && cp /source/qrop.db /data/qrop.db \
    && printf '{"db_path":"/data/qrop.db"}\n' > /data/config.json \
    && chown -R app:app /source /data

USER app

EXPOSE 8080

CMD ["python", "/source/main.py", "--lan", "--no-browser"]
