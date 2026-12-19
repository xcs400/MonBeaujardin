
#!/usr/bin/env bash

# Lance l'interface de saisie DBGarden sous Linux
# (à lancer depuis n'importe où : le script se place à la racine du dépôt)
# Installe automatiquement l'environnement au premier lancement.

cd "$(dirname "$0")/.." || exit 1

# Vérifie la présence de Python 3
if ! command -v python3 >/dev/null 2>&1; then
    echo "Erreur : Python 3 n'est pas installé."
    exit 1
fi

# Création de l'environnement virtuel si nécessaire
if [ ! -f ".venv/bin/python" ]; then
    echo "Création de l'environnement virtuel..."
    python3 -m venv .venv || exit 1
    .venv/bin/python -m pip install --upgrade pip || exit 1
fi

# Un venv existant peut ne plus contenir pip (par exemple après un changement
# d'interpréteur Python).
if ! .venv/bin/python -m pip --version >/dev/null 2>&1; then
    echo "Restauration de pip dans l'environnement virtuel..."
    .venv/bin/python -m ensurepip --upgrade || {
        echo "Échec de l'installation de pip dans le venv."
        exit 1
    }
    .venv/bin/python -m pip install --upgrade pip || exit 1
fi

# Installation des dépendances
echo "Installation des dépendances..."
.venv/bin/python -m pip install -q -r requirements.txt || {
    echo "Échec de l'installation des dépendances."
    exit 1
}

# Lancement de l'application
echo "Lancement de DBGarden..."
.venv/bin/python main.py
