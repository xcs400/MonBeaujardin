#!/usr/bin/env bash
set -e

# ── Recopier les skills Pi depuis le workspace (persistant) ─────────────────
# Si /home/node est un volume monté, les fichiers de l'image Docker sont masqués.
# Ce script recopie les skills depuis /workspace/pi-docker/skills/ (monté sur le
# workspace de l'hôte) vers /home/node/.agents/skills/ à chaque démarrage.
if [ -d "/workspace/pi-docker/skills" ]; then
    echo ">> Installation des skills Pi depuis /workspace/pi-docker/skills/"
    mkdir -p /home/node/.agents/skills
    cp -r /workspace/pi-docker/skills/* /home/node/.agents/skills/ 2>/dev/null || true
    chown -R node:node /home/node/.agents/skills 2>/dev/null || true
    echo ">> Skills installés :"
    ls -1 /home/node/.agents/skills/ 2>/dev/null || true
fi

# ── Exécuter la commande originale (pi) ─────────────────────────────────────
exec "$@"
