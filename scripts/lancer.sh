#!/usr/bin/env bash
set -e

cd "$(dirname "$0")/.." || exit 1

venv_python=".venv/bin/python"

if [ ! -x "$venv_python" ]; then
    echo "Erreur : le venv est absent ou incomplet (.venv/bin/python introuvable)." >&2
    echo "Lancez d'abord ./scripts/install.sh pour créer l'environnement et installer les dépendances." >&2
    exit 1
fi

if ! "$venv_python" -c 'import sys; raise SystemExit(sys.prefix == sys.base_prefix)'; then
    echo "Erreur : .venv/bin/python ne correspond pas à un environnement virtuel valide." >&2
    echo "Lancez ./scripts/install.sh pour le recréer et installer les dépendances." >&2
    exit 1
fi

if [ ! -f "main.py" ]; then
    echo "Erreur : main.py est introuvable dans le dossier du projet." >&2
    exit 1
fi

if ! "$venv_python" - <<'PY'
from importlib.util import find_spec
import sys

modules = ("nicegui", "streamlit", "pandas", "openpyxl", "requests", "bs4", "lxml")
missing = [module for module in modules if find_spec(module) is None]
if missing:
    print("Modules absents : " + ", ".join(missing), file=sys.stderr)
    raise SystemExit(1)
PY
then
    echo "Erreur : une ou plusieurs dépendances de l'application sont absentes du venv." >&2
    echo "Lancez ./scripts/install.sh pour les installer ou les mettre à jour." >&2
    exit 1
fi

if ! "$venv_python" -m pip check; then
    echo "Erreur : des dépendances du venv sont incompatibles." >&2
    echo "Lancez ./scripts/install.sh pour les mettre à jour." >&2
    exit 1
fi

echo "Venv valide. Lancement de l'application..."
exec "$venv_python" main.py "$@"
