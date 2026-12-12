"""Page Analyses : prix de vente saisis dans Qrop comparés aux prix bio du marché (RNM).

Port de l'onglet « Prix marché bio » de l'appli Streamlit `app.py`. La lecture du site
(réseau, pause de politesse) est bloquante : elle tourne dans un thread, produit par
produit, pour garder l'interface réactive et afficher la progression.
"""
from __future__ import annotations

import appstate
import marche
import rnm
from nicegui import run, ui
from store import QropError
from ui_kit import notify_error, page_frame, require_db
from views_cumul import XLSX, fixed

COMPARE_COLUMNS = [
    {"name": "culture", "label": "Culture", "field": "culture", "align": "left"},
    {"name": "variete", "label": "Variété", "field": "variete", "align": "left"},
    {"name": "prix_qrop", "label": "Prix Qrop (€/kg)", "field": "prix_qrop", "align": "right"},
    {"name": "prix_marche", "label": "Prix marché bio (€/kg) 🔗", "field": "prix_marche",
     "align": "right"},
    {"name": "ecart", "label": "Écart (€)", "field": "ecart", "align": "right"},
    {"name": "ecart_pct", "label": "Écart (%)", "field": "ecart_pct", "align": "right"},
    {"name": "minmax", "label": "Min–max marché", "field": "minmax", "align": "right"},
    {"name": "n", "label": "Variantes", "field": "n", "align": "right"},
    {"name": "date", "label": "Cotation du", "field": "date", "align": "left"},
    {"name": "suggestion", "label": "Suggestion", "field": "suggestion", "align": "left"},
]
DETAIL_COLUMNS = [{"name": k, "label": label, "field": k,
                   "align": "right" if k in ("prix_moyen", "variation", "mini", "maxi", "qte")
                   else "left"} for k, label in marche.DETAIL_LABELS.items()]
LINK_CELL = ('<q-td :props="props"><a v-if="props.row.url && props.value" :href="props.row.url" '
             'target="_blank" rel="noopener">{{ props.value }}</a>'
             '<span v-else>{{ props.value }}</span></q-td>')


def new_state() -> dict:
    return {"basis": "base", "force": False, "tol": 10, "stage": None, "crop": None,
            "entries": {}, "excl": {}, "conv": {}, "hist": {}, "busy": False, "fatal": None}


def render() -> None:
    store = appstate.STORE
    with page_frame("analyses"):
        if not require_db():
            return
        state = new_state()

        def qprices():
            try:
                return marche.qrop_prices(store.path, state["basis"])
            except Exception as e:                                   # base absente, fichier non Qrop…
                raise QropError(f"Impossible de lire la base : {e}") from e

        ui.label("Analyses").classes("text-2xl font-bold")
        ui.label("Prix de vente saisis dans Qrop comparés aux prix bio du marché "
                 "(RNM FranceAgriMer).").classes("text-grey-7")
        try:
            qp0 = qprices()
        except QropError as e:
            ui.label(str(e)).classes("text-negative p-4")
            return

        with ui.expansion("Options de calcul", icon="tune").classes("w-full no-print").props("dense"):
            ui.radio(marche.PRICE_BASES, value=state["basis"],
                     on_change=lambda e: (state.update(basis=e.value), results.refresh())
                     ).props("dense")
            ui.label("Dans Qrop, le prix se rapporte à l'unité choisie sur la plantation. Si une "
                     "culture est saisie en g avec un prix de 3, c'est presque sûrement 3 €/kg : "
                     "garde alors « par kg ».").classes("text-caption text-grey-7")
        if qp0.empty:
            ui.label("Aucun prix de vente saisi dans Qrop (champ « prix moyen » des plantations)."
                     ).classes("text-grey-7 p-4")
            return

        # ------------------------------------------------------------ correspondance
        inputs: dict[str, ui.input] = {}
        crops = sorted(qp0["culture"].unique())
        with ui.expansion("Correspondance culture Qrop → produit RNM", icon="link",
                          value=not marche.load_mapping()).classes("w-full no-print").props("dense"):
            ui.label("Saisis le code de la page RNM (ex. M3027 pour rnm.franceagrimer.fr/prix?M3027) "
                     "ou le nom du produit. Laisse vide pour ignorer une culture."
                     ).classes("text-caption text-grey-7")
            with ui.grid(columns=2).classes("gap-x-4 gap-y-1 items-center max-w-xl"):
                for row in marche.mapping_rows(crops):
                    ui.label(row["culture"])
                    inputs[row["culture"]] = ui.input(value=row["code"]).props("dense outlined")
            ui.button("Enregistrer la correspondance", icon="save",
                      on_click=lambda: save_mapping()).props("flat no-caps")

        def codes() -> dict[str, str]:
            return {c: (i.value or "").strip() for c, i in inputs.items()}

        def save_mapping() -> None:
            try:
                marche.save_mapping(codes())
            except OSError as e:
                notify_error(QropError(f"Enregistrement impossible : {e}"))
                return
            ui.notify("Correspondance enregistrée.", type="positive")

        # ------------------------------------------------------------ actions
        with ui.row().classes("w-full items-center gap-4 no-print"):
            ui.checkbox("Ignorer le cache (6 h)", on_change=lambda e: state.update(force=bool(e.value)))
            go_btn = ui.button("Récupérer les prix en direct", icon="sync",
                               on_click=lambda: go()).props("color=primary")
            ui.label("Écart toléré (%)").classes("text-grey-8")
            ui.slider(min=0, max=50, value=state["tol"],
                      on_change=lambda e: (state.update(tol=e.value), results.refresh())
                      ).props("label").classes("w-48")
        progress = ui.linear_progress(value=0, show_value=False).classes("w-full")
        progress.set_visibility(False)
        status = ui.label().classes("text-grey-7")

        async def go() -> None:
            if state["busy"]:
                return
            todo = {c: k for c, k in codes().items() if k}
            if not todo:
                ui.notify("Aucune correspondance renseignée.", type="warning")
                return
            state.update(busy=True, fatal=None)
            go_btn.disable()
            progress.set_value(0)
            progress.set_visibility(True)
            try:
                for i, (crop, code) in enumerate(todo.items(), start=1):
                    status.set_text(f"Lecture du RNM : {crop}…")
                    entry = await run.io_bound(marche.fetch_entry, crop, code, state["force"])
                    state["entries"][crop] = entry
                    progress.set_value(i / len(todo))
                    if entry.fatal:                                  # réseau coupé, blocage anti-robot
                        state["fatal"] = entry.error
                        break
            finally:
                state["busy"] = False
                go_btn.enable()
                progress.set_visibility(False)
                status.set_text("")
            results.refresh()

        # ------------------------------------------------------------ résultats
        @ui.refreshable
        def results() -> None:
            try:
                qp = qprices()
            except QropError as e:
                notify_error(e)
                return
            if state["fatal"]:
                ui.label(f"Arrêt : {state['fatal']}").classes("text-negative")
            entries = state["entries"]
            fetched = marche.usable(entries)
            if not fetched:
                ui.label("Clique sur « Récupérer les prix en direct » pour lire les cotations bio."
                         ).classes("text-grey-7 p-2")
                errors_box(entries)
                return
            stage_list = marche.stages(entries)
            if state["stage"] not in stage_list:
                state["stage"] = marche.default_stage(stage_list)
            ui.select(stage_list, value=state["stage"], label="Stade de référence",
                      on_change=lambda e: (state.update(stage=e.value), results.refresh())
                      ).props("dense outlined").classes("w-64").tooltip(
                "Expédition = départ ferme/station, Grossistes = marchés de gros, détail = prix "
                "consommateur. Prix HT sauf mention.")
            cmp_df = marche.compare(qp, entries, state["stage"], state["excl"], state["tol"])
            t = ui.table(columns=COMPARE_COLUMNS, rows=marche.compare_rows(cmp_df, fixed),
                         row_key="_id", pagination={"rowsPerPage": 0}).props(
                "flat bordered dense hide-pagination").classes("w-full cumul")
            t.add_slot("body-cell-prix_marche", LINK_CELL)
            if skipped := marche.not_compared(qp):
                ui.label("Non comparés (unité autre que le kg) : " + ", ".join(skipped)
                         ).classes("text-caption text-grey-7")
            ui.label("Prix de référence = médiane des variantes bio vendues au kg, au stade choisi. "
                     "Les variantes sont listées dans le détail ci-dessous."
                     ).classes("text-caption text-grey-7")
            ui.button("Exporter la comparaison (Excel)", icon="download",
                      on_click=lambda: ui.download(marche.excel(cmp_df), "qrop_prix_marche.xlsx",
                                                   XLSX)).props("flat no-caps dense").classes("no-print")
            ui.separator()
            detail_section(fetched)
            errors_box(entries)

        def detail_section(fetched: dict[str, marche.Entry]) -> None:
            ui.label("Détail par légume : variantes et historique").classes("text-h6")
            names = sorted(fetched)
            if state["crop"] not in fetched:
                state["crop"] = names[0]
            crop = state["crop"]
            entry = fetched[crop]
            ui.select(names, value=crop, label="Légume",
                      on_change=lambda e: (state.update(crop=e.value), results.refresh())
                      ).props("dense outlined").classes("w-64")
            with ui.row().classes("items-center gap-4"):
                ui.link("Page RNM (prix du jour)", entry.url, new_tab=True)
                ui.link("Historique 12 mois", marche.history_url(entry), new_tab=True)
                when = f"{entry.when:%d/%m/%Y %H:%M}" if entry.when else ""
                ui.label(f"Relevé le {when} " + ("(cache local)" if entry.cached else "(en direct)")
                         ).classes("text-caption text-grey-7")

            excluded = state["excl"].setdefault(crop, set())

            def on_excl(e) -> None:
                state["excl"][crop] = set(e.value or [])
                results.refresh()

            ui.select(marche.variants(entry), multiple=True, value=sorted(excluded),
                      label="Variantes à exclure du prix de référence", on_change=on_excl
                      ).props("dense outlined use-chips clearable").classes("w-full")
            ui.label("Utile quand une variante n'a rien à voir avec ta production "
                     "(ex. carottes sablées vs carottes lavées).").classes("text-caption text-grey-7")
            ui.checkbox("Afficher aussi le conventionnel", value=state["conv"].get(crop, False),
                        on_change=lambda e: (state["conv"].__setitem__(crop, bool(e.value)),
                                             results.refresh()))
            frame = marche.detail(entry, state["stage"], excluded, state["conv"].get(crop, False))
            ui.table(columns=DETAIL_COLUMNS, rows=marche.detail_rows(frame, fixed), row_key="_id",
                     pagination={"rowsPerPage": 0}).props(
                "flat bordered dense hide-pagination").classes("w-full cumul")

            async def load_history() -> None:
                try:
                    state["hist"][crop] = await run.io_bound(marche.fetch_history, entry,
                                                             state["force"])
                except rnm.RnmError as e:
                    state["hist"][crop] = str(e)
                except Exception as e:                                # page de format inattendu
                    state["hist"][crop] = f"Historique illisible : {e}"
                results.refresh()

            ui.button("Charger l'historique 12 mois", icon="show_chart",
                      on_click=load_history).props("flat no-caps dense").classes("no-print")
            hist = state["hist"].get(crop)
            if isinstance(hist, str):
                ui.label(hist).classes("text-negative")
            elif hist is not None:
                labels, series = marche.history_series(hist)
                if not series:
                    ui.label("Historique téléchargé mais format non reconnu : ouvre le lien « "
                             "Historique 12 mois » (HTML brut dans .rnm_cache).").classes("text-grey-7")
                else:
                    ui.echart({"tooltip": {"trigger": "axis"}, "legend": {"type": "scroll"},
                               "grid": {"containLabel": True},
                               "xAxis": {"type": "category", "data": labels},
                               "yAxis": {"type": "value", "name": "€"},
                               "series": [{"name": n, "type": "line", "data": v, "showSymbol": False,
                                           "connectNulls": True} for n, v in series.items()]}
                              ).classes("w-full h-80")

        def errors_box(entries: dict[str, marche.Entry]) -> None:
            if errs := marche.errors(entries):
                with ui.expansion(f"⚠️ {len(errs)} produit(s) non lus", icon="warning").classes("w-full"):
                    for crop, e in errs.items():
                        ui.label(f"{crop} ({e.code}) : {e.error}")

        # Prix déjà lus il y a moins de 6 h (cache disque) : affichés sans aucun accès réseau.
        state["entries"] = marche.cached_entries(codes())
        if state["entries"]:
            status.set_text("Prix chargés depuis le cache local (moins de 6 h).")
        results()
