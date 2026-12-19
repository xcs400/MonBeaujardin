"""Calendrier Hortaplan (calendrier_hortaplan.json) décodé pour l'aide du formulaire de série."""
from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from monbeaujardin.paths import DATA_DIR

PATH = DATA_DIR / "calendrier_hortaplan.json"
MONTHS = ["janv.", "févr.", "mars", "avr.", "mai", "juin",
          "juil.", "août", "sept.", "oct.", "nov.", "déc."]
STEPS = {                     # libellé lisible et ordre d'affichage
    "semis_sous_abri": ("Semis sous abri", 0),
    "semis_en_pleine_terre": ("Semis en pleine terre", 1),
    "mise_en_place_des_plants": ("Mise en place des plants", 2),
    "plantation": ("Plantation", 3),
}
FROST = {
    "non_renseigne_ou_non_applicable": "non renseigné",
    "tres_faible": "très faible", "faible": "faible", "modere": "modéré", "eleve": "élevé",
}
def normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", str(text).lower())
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


@lru_cache(maxsize=1)
def load() -> dict:
    return json.loads(PATH.read_text(encoding="utf-8"))


def lines_for(crop: str) -> list[dict]:
    """Lignes du fichier pour une culture : les clés sont les noms exacts de la base."""
    wanted = normalize(crop)
    for key, lines in load()["cultures"].items():
        if normalize(key) == wanted:
            return lines
    return []


def day_label(point: dict) -> str:
    day, month = (int(x) for x in point["jour_mois"].split("-"))
    text = f"{day} {MONTHS[month - 1]}"
    return text + (" (année suivante)" if point.get("decalage_annee") else "")


def window_label(window: dict | None) -> str:
    if not window or not window.get("debut") or not window.get("fin"):
        return "—"       # pas de récolte pour cette ligne
    return f"{day_label(window['debut'])} → {day_label(window['fin'])}"


def decode(crop: str) -> list[dict]:
    """[{name, lines:[...]}] : un groupe par variante (courge butternut, potimarron…)."""
    groups: dict[str | None, list[dict]] = {}
    for line in sorted(lines_for(crop), key=lambda l: (
            STEPS.get(l["etape"], (l["etape"], 9))[1], l["id"])):
        groups.setdefault(line.get("variante"), []).append(line)
    return [{
        "variant": variant,
        "name": crop if not variant else f"{crop} — {variant}",
        "lines": [{
            "step": STEPS.get(l["etape"], (l["etape"], 9))[0],
            "window": window_label(l.get("fenetre_etape")),
            "harvest": window_label(l.get("fenetre_recolte")),
            "frost": FROST.get(l.get("risque_gel"), str(l.get("risque_gel"))),
            "starred": bool(l.get("indicateur_final")),
            "secondary": l.get("code_secondaire"),
            "under_cover": l["etape"] == "semis_sous_abri",
        } for l in lines],
    } for variant, lines in sorted(groups.items(), key=lambda g: (g[0] is not None, g[0] or ""))]


def source_note() -> str:
    data = load()
    place = data.get("localisation", {})
    return (f"Hortaplan — {place.get('nom', '')} ({place.get('departement', '')}), "
            f"altitude {place.get('altitude_m', '?')} m. Fenêtres récurrentes, sans année fixe.")
