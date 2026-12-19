"""Chemins de référence de l'application (un seul endroit à modifier si l'arborescence change).

    PROJECT_ROOT   racine du dépôt (là où vivent main.py, config.json, backups/, imports/…)
    DATA_DIR       données livrées avec l'application : base d'exemple, correspondances JSON,
                   calendrier Hortaplan, illustrations

Les variables d'environnement DBGARDEN_* (voir le Dockerfile) permettent de déplacer
chacun de ces fichiers hors du dépôt, par exemple vers un volume Docker.
"""
from __future__ import annotations

from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_DIR.parent
DATA_DIR = PROJECT_ROOT / "data"
