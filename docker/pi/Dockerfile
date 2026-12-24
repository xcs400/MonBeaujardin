# Agent Pi avec son interface web (Pi Web) : image officielle + navigateur headless, curl et git.
#
# L'image officielle (node:22-bookworm-slim, utilisateur « node ») contient déjà bash, git, openssh-client
# et ca-certificates, mais ni Chromium ni curl, et pas de dossier /workspace.
ARG PI_WEB_VERSION=latest
FROM ghcr.io/agegr/pi-web:${PI_WEB_VERSION}

USER root

# chromium + polices : navigation headless et captures d'écran ; curl : requêtes web depuis le shell de l'agent ;
# ripgrep et jq : recherche dans le code et lecture de JSON.
# Pour lancer les tests de MonBeauJardin depuis l'agent, ajouter python3 python3-venv python3-pip à cette liste.
RUN apt-get update \
    && apt-get install -y --no-install-recommends chromium fonts-liberation curl ripgrep jq sudo \
    && rm -rf /var/lib/apt/lists/* \
    && echo "node ALL=(ALL) NOPASSWD:ALL" > /etc/sudoers.d/pi-agent \
    && chmod 0440 /etc/sudoers.d/pi-agent

# /workspace n'existe pas dans l'image officielle : sans ce dossier, le volume serait créé par root et
# l'agent (utilisateur node) ne pourrait pas y écrire. Un volume nommé reprend les droits de l'image.
RUN mkdir -p /workspace /home/node/pi-cwd \
    && chown node:node /workspace /home/node/pi-cwd

# Chromium dans un conteneur : pas de sandbox (conteneur non privilégié), /dev/shm souvent trop petit, pas de GPU.
# Le lanceur Debian lit /etc/chromium.d/ : valable pour toute commande « chromium », y compris via Puppeteer.
RUN mkdir -p /etc/chromium.d \
    && echo 'export CHROMIUM_FLAGS="$CHROMIUM_FLAGS --no-sandbox --disable-dev-shm-usage --disable-gpu"' \
        > /etc/chromium.d/container-flags

ENV PUPPETEER_SKIP_DOWNLOAD=1 \
    PUPPETEER_EXECUTABLE_PATH=/usr/bin/chromium \
    CHROME_PATH=/usr/bin/chromium \
    GIT_CONFIG_GLOBAL=/home/node/.pi/agent/git/config \
    PI_GIT_CREDENTIALS=/home/node/.pi/agent/git/credentials

COPY pi-entrypoint.sh /usr/local/bin/pi-entrypoint.sh
RUN chmod +x /usr/local/bin/pi-entrypoint.sh

USER node

# Définir un ENTRYPOINT réinitialise le CMD de l'image de base : on le redéclare (WORKDIR /app est hérité).
ENTRYPOINT ["/usr/local/bin/pi-entrypoint.sh"]
CMD ["node", "bin/pi-web.js"]
