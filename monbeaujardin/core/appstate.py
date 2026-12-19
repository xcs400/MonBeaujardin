"""État partagé de l'application (base ouverte + réglages)."""
from __future__ import annotations

import logging
import os
from pathlib import Path

from monbeaujardin.core import config
from monbeaujardin.core.store import Store
from monbeaujardin.paths import DATA_DIR

STORE: Store = Store()
CFG: dict = {}


def init() -> None:
    """(Re)lit la configuration et ouvre la base. Appelé au démarrage."""
    global STORE, CFG
    CFG = config.load()
    path = CFG["db_path"] or ""
    if not path and not os.environ.get("DBGARDEN_NO_SAMPLE"):   # repli : base d'exemple
        sample = DATA_DIR / "dbgarden.db"
        path = str(sample) if sample.is_file() else ""
    STORE = Store(path, CFG["read_only"])
    try:
        for message in STORE.apply_data_fixes():
            logging.getLogger(__name__).info("Correction de la base : %s", message)
    except Exception:       # une correction ratée ne doit jamais empêcher l'ouverture de la base
        logging.getLogger(__name__).exception("Correction de données impossible")


def set_option(**changes) -> None:
    CFG.update(changes)
    config.update(**changes)
    if "read_only" in changes:
        STORE.read_only = bool(changes["read_only"])


def use_database(path: str) -> None:
    STORE.set_path(path)
    try:
        STORE.apply_data_fixes()        # convertit aussi une base à l'ancien format
    except Exception:
        logging.getLogger(__name__).exception("Correction de données impossible")
    set_option(db_path=str(path))
