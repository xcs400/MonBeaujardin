"""Calendrier Hortaplan (calendrier_hortaplan.json) décodé pour l'aide du formulaire de série."""
from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

PATH = Path(__file__).resolve().with_name("calendrier_hortaplan.json")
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
# Cultures de la base dont le nom ne correspond pas à une clé du fichier.
ALIASES = {
    "chou kale": ["choux-kale"], "chou de bruxelles": ["choux-de-bruxelles"],
    "chou pomme": ["choux", "choux-rouges", "choux-de-milan"], "chou fleur": ["choux-fleurs"],
    "chou rave": ["choux-raves"],
    "courge": ["courges-butternut", "courges-musquees", "courges-spaghetti",
               "potimarrons", "potirons"],
    "celeri": ["celeri-branche", "celeri-rave"], "fraisier": ["fraises"],
    "laitue": ["laitues-romaines", "salades"], "patate douce": ["patates-douces"],
    "pois": ["petits-pois", "pois-mange-tout"],
    "pomme de terre": ["pommes-de-terre", "pommes-de-terre-primeurs"],
    "radis rose": ["radis"], "tomate": ["tomates", "tomates-cerises"],
}


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", str(text).lower())
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


@lru_cache(maxsize=1)
def load() -> dict:
    return json.loads(PATH.read_text(encoding="utf-8"))


def _stem(text: str) -> str:
    """Nom normalisé, chaque mot sans pluriel : « Choux-fleurs » et « chou-fleur » coïncident."""
    return " ".join(w.rstrip("sx") for w in normalize(text.replace("-", " ")).split())


def _find(cultures: dict, name: str) -> str | None:
    wanted = _stem(name)
    return next((key for key in cultures if _stem(key) == wanted), None)


def keys_for(crop: str) -> list[str]:
    """Clés du fichier correspondant à une culture (alias, sinon même nom, singulier ou pluriel)."""
    cultures = load()["cultures"]
    names = ALIASES.get(normalize(crop), [crop])
    found = [_find(cultures, n) for n in names]
    return list(dict.fromkeys(k for k in found if k))


def day_label(point: dict) -> str:
    day, month = (int(x) for x in point["jour_mois"].split("-"))
    text = f"{day} {MONTHS[month - 1]}"
    return text + (" (année suivante)" if point.get("decalage_annee") else "")


def window_label(window: dict | None) -> str:
    if not window or not window.get("debut") or not window.get("fin"):
        return "—"       # pas de récolte pour cette ligne
    return f"{day_label(window['debut'])} → {day_label(window['fin'])}"


def decode(crop: str) -> list[dict]:
    """[{key, name, lines:[{step, window, harvest, frost, starred, secondary}]}], lignes triées."""
    data = load()
    result = []
    for key in keys_for(crop):
        lines = sorted(data["cultures"][key],
                       key=lambda l: (STEPS.get(l["etape"], (l["etape"], 9))[1], l["id"]))
        result.append({
            "key": key,
            "name": key.replace("-", " ").capitalize(),
            "lines": [{
                "step": STEPS.get(l["etape"], (l["etape"], 9))[0],
                "window": window_label(l.get("fenetre_etape")),
                "harvest": window_label(l.get("fenetre_recolte")),
                "frost": FROST.get(l.get("risque_gel"), str(l.get("risque_gel"))),
                "starred": bool(l.get("indicateur_final")),
                "secondary": l.get("code_secondaire"),
                "under_cover": l["etape"] == "semis_sous_abri",
            } for l in lines],
        })
    return result


def source_note() -> str:
    data = load()
    place = data.get("localisation", {})
    return (f"Hortaplan — {place.get('nom', '')} ({place.get('departement', '')}), "
            f"altitude {place.get('altitude_m', '?')} m. Fenêtres récurrentes, sans année fixe.")
