"""Configuration persistante (config.json, partagée avec l'appli d'analyses Streamlit)."""
from __future__ import annotations

import json
import os
from pathlib import Path

from monbeaujardin.paths import PROJECT_ROOT

CONFIG_FILE = Path(os.environ.get("DBGARDEN_CONFIG", PROJECT_ROOT / "config.json"))

DEFAULTS = {
    "db_path": "",             # chemin du fichier DBGarden
    "date_display": "week",    # "week" (S41) ou "full" (31-12-2026)
    "show_supplier": False,    # afficher le fournisseur à côté de la variété
    "read_only": False,        # verrou d'écriture manuel
    "secret": "",              # secret de session (généré)
    "password_enabled": True,  # protéger l'application par un mot de passe (Paramètres → User)
    "password_hash": "",       # mot de passe choisi (haché) ; vide = mot de passe initial de l'environnement
}


def load() -> dict:
    try:
        data = json.loads(CONFIG_FILE.read_text("utf-8"))
    except (OSError, ValueError):
        data = {}
    return {**DEFAULTS, **data}


def save(cfg: dict) -> None:
    CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=1), "utf-8")


def update(**changes) -> dict:
    """Met à jour quelques clés sans toucher aux autres."""
    cfg = load()
    cfg.update(changes)
    save(cfg)
    return cfg
