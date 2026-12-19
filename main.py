"""DBGarden – saisie et suivi : point d'entrée.

    python main.py                 # navigateur local, http://localhost:8080
    python main.py --native        # fenêtre dédiée (nécessite pywebview)
    python main.py --lan           # accessible depuis une tablette du réseau local
                                   # (exige un mot de passe : Paramètres → User, ou DBGARDEN_UI_PASSWORD)
"""
from __future__ import annotations

import argparse
import os
import secrets
import sys

from nicegui import app, ui

from monbeaujardin.core import appstate
from monbeaujardin.core import auth
from monbeaujardin.core import config
from monbeaujardin.views import views_analyses
from monbeaujardin.views import views_parametres
from monbeaujardin.views import views_tasks
from monbeaujardin.views import views_recoltes
from monbeaujardin.views import views_plan
from monbeaujardin.views import views_parcellaire
from monbeaujardin.views import views_plan_parcelles
from monbeaujardin.views.ui_kit import secured

from monbeaujardin.logic.variety_images import IMAGE_DIR

appstate.init()
app.add_static_files("/illustrations_potager", str(IMAGE_DIR))


@ui.page("/")
def index() -> None:
    """Au lancement, l'application s'ouvre sur la liste des tâches."""
    app.storage.user["tasks_tab"] = "liste"
    ui.navigate.to("/taches")


@ui.page("/recoltes")
@secured
def recoltes() -> None:
    views_recoltes.render()


@ui.page("/parametres")
@secured
def parametres() -> None:
    views_parametres.render()


@ui.page("/plan")
@secured
def plan() -> None:
    views_plan.render()


@ui.page("/parcellaire")
@secured
def parcellaire() -> None:
    views_parcellaire.render()


@ui.page("/taches")
@secured
def taches() -> None:
    views_tasks.render()


@ui.page("/analyses")
@secured
def analyses() -> None:
    views_analyses.render()

    
def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--lan", action="store_true", help="écouter sur le réseau local")
    ap.add_argument("--native", action="store_true", help="fenêtre dédiée (pywebview)")
    ap.add_argument("--no-browser", action="store_true")
    args, _ = ap.parse_known_args()
    if args.lan and auth.enabled() and not auth.has_password():
        sys.exit("Refus : --lan donne accès en écriture à ta base. Définis d'abord un mot de passe :\n"
                 "  Linux/macOS :  DBGARDEN_UI_PASSWORD=monmotdepasse python main.py --lan\n"
                 "  Windows     :  set DBGARDEN_UI_PASSWORD=monmotdepasse  puis  python main.py --lan\n"
                 "(ou décoche la protection dans Paramètres → User si tu veux vraiment t'en passer)")
    if args.lan and not auth.enabled():
        print("Attention : le mot de passe est désactivé (Paramètres → User) et l'application est "
              "accessible depuis le réseau local.", file=sys.stderr)
    cfg = config.load()
    if not cfg["secret"]:
        cfg = config.update(secret=secrets.token_hex(24))
    ui.run(title="MonBeauJardin", language="fr", host="0.0.0.0" if args.lan else "127.0.0.1",
           port=args.port, reload=False, show=not args.no_browser, native=args.native,
           storage_secret=cfg["secret"], favicon="🥕")


if __name__ in {"__main__", "__mp_main__"}:
    main()
