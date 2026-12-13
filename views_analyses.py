"""Page Analyses : prix de vente saisis dans Qrop comparés aux prix bio du marché (RNM).

Port de l'onglet « Prix marché bio » de l'appli Streamlit `app.py`. La lecture du site
(réseau, pause de politesse) est bloquante : elle tourne dans un thread, produit par
produit, pour garder l'interface réactive et afficher la progression.
"""
from __future__ import annotations

import appstate
import marche
import rnm
from collections import Counter

from nicegui import app, run, ui
from store import QropError
from ui_kit import notify_error, page_frame, require_db
import views_cumul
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
             'target="_blank" rel="noopener" @click.stop>{{ props.value }}</a>'
             '<span v-else>{{ props.value }}</span></q-td>')


def new_state() -> dict:
    saved_tab = app.storage.user.get("analysis_tab", "prix")
    if saved_tab not in ("prix", "cumul"):
        saved_tab = "prix"
    return {"tab": saved_tab, "basis": "base", "force": False, "tol": 10,
            "stage": None, "crop": None,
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

        tab_state = {"cumul": None, "cumul_refresh": None}

        def switch_tab(tab: str) -> None:
            state["tab"] = tab
            app.storage.user["analysis_tab"] = tab
            prix_box.set_visibility(tab == "prix")
            cumul_box.set_visibility(tab == "cumul")
            if tab == "cumul":
                if tab_state["cumul"] is None:               # construit à la première ouverture
                    years = store.harvest_years()
                    tab_state["cumul"] = views_cumul.new_state(
                        int(years[-1]) if years else None, "analysis_cumul_subtab")
                    with cumul_box:
                        tab_state["cumul_refresh"] = views_cumul.render(tab_state["cumul"])
                else:
                    tab_state["cumul_refresh"]()             # relit la base

        with ui.row().classes("w-full items-center gap-2 no-print"):
            ui.label("Analyses").classes("text-2xl font-bold")
            with ui.tabs(value=state["tab"], on_change=lambda e: switch_tab(e.value)
                         ).props("dense no-caps").classes("ml-4"):
                ui.tab("prix", "Prix du marché", icon="storefront")
                ui.tab("cumul", "Cumul", icon="functions")
        prix_box = ui.column().classes("w-full gap-2")
        cumul_box = ui.column().classes("w-full gap-2")
        cumul_box.set_visibility(False)
        with prix_box:
            ui.label("Prix de vente saisis dans Qrop comparés aux prix bio du marché "
                     "(RNM FranceAgriMer).").classes("text-grey-7")
            try:
                qp0 = qprices()
            except QropError as e:
                ui.label(str(e)).classes("text-negative p-4")
                if state["tab"] == "cumul":
                    switch_tab("cumul")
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

            # ------------------------------------------------------------ modification d'un prix
            def open_price(crop: str, variety: str, market: float | None, stage: str | None) -> None:
                """Dialogue : prix actuel, prix du marché, nouveau prix, portée (toutes les séries ou une année)."""
                try:
                    plantings = store.variety_price_plantings(crop, variety, state["basis"])
                except QropError as e:
                    notify_error(e)
                    return
                if not plantings:
                    ui.notify("Aucune série vendue au kg ou au g pour cette variété.", type="warning")
                    return
                known = [p["price_kg"] for p in plantings if p["price_kg"]]
                average = round(sum(known) / len(known), 2) if known else None
                years = Counter(p["year"] for p in plantings if p["year"])
                scopes = {"all": f"Toutes les séries ({len(plantings)})",
                          **{y: f"Année {y} ({n} série{'s' if n > 1 else ''})" for y, n in sorted(years.items())}}

                with ui.dialog() as dlg, ui.card().classes("w-[min(540px,96vw)] gap-3"):
                    with ui.row().classes("items-center gap-2"):
                        ui.icon("euro", size="sm", color="primary")
                        ui.label(f"Prix de vente : {crop} · {variety}").classes("text-lg font-bold")
                    with ui.row().classes("w-full gap-4"):
                        for icon, title, value in (
                                ("sell", "Prix actuel", f"{fixed(average, 2)} €/kg" if average else "non renseigné"),
                                ("storefront", f"Marché bio{f' ({stage})' if stage else ''}",
                                 f"{fixed(market, 2)} €/kg" if market is not None else "aucun prix")):
                            with ui.card().tight().classes("px-3 py-2 grow"):
                                with ui.row().classes("items-center gap-1 text-grey-7"):
                                    ui.icon(icon, size="xs")
                                    ui.label(title).classes("text-caption")
                                ui.label(value).classes("text-subtitle1")
                    price_in = ui.number("Nouveau prix (€/kg)", value=average if average else market,
                                         min=0, step=0.1, format="%.2f").props("outlined dense").classes("w-full")
                    with price_in.add_slot("prepend"):
                        ui.icon("euro")
                    with ui.row().classes("w-full items-center"):
                        apply_btn = ui.button(
                            f"Appliquer le prix du marché ({fixed(market, 2)} €)" if market is not None
                            else "Appliquer le prix du marché", icon="storefront",
                            on_click=lambda: price_in.set_value(round(market, 2))).props("flat no-caps")
                        if market is None:
                            apply_btn.disable()
                            apply_btn.tooltip("Aucun prix bio lu pour cette culture au stade choisi.")
                        gap = ui.label().classes("text-caption text-grey-7 ml-auto")
                    scope = ui.select(scopes, value="all", label="Appliquer à").props("outlined dense").classes("w-full")
                    with scope.add_slot("prepend"):
                        ui.icon("date_range")
                    preview = ui.label().classes("whitespace-pre-line text-sm")
                    note = ui.label().classes("text-caption text-grey-7")
                    if state["basis"] == "planting" and any(p["unit"] == "g" for p in plantings):
                        note.set_text("Le prix est reconverti dans l'unité de chaque série (ex. par g).")

                    def concerned() -> list[dict]:
                        return [p for p in plantings if scope.value == "all" or p["year"] == scope.value]

                    def update() -> None:
                        rows = concerned()
                        counts = Counter(p["price_kg"] for p in rows)
                        parts = [f"{n} × " + (f"{fixed(v, 2)} €" if v else "sans prix")
                                 for v, n in sorted(counts.items(), key=lambda kv: (kv[0] is None, kv[0] or 0))]
                        text = f"{len(rows)} série(s) modifiée(s). Prix actuels : " + ", ".join(parts) + "."
                        if len(counts) > 1:
                            text += "\n⚠️ Ces séries ont des prix différents : ils seront tous remplacés."
                        preview.set_text(text)
                        v, ref = price_in.value, market
                        gap.set_text("" if not v or ref is None else
                                     f"Écart avec le marché : {100 * (v - ref) / ref:+.1f} %".replace(".", ","))

                    price_in.on_value_change(lambda _: update())
                    scope.on_value_change(lambda _: update())
                    update()

                    def save() -> None:
                        year = None if scope.value == "all" else int(scope.value)
                        try:
                            n = store.set_variety_price(crop, variety, price_in.value, state["basis"], year)
                        except QropError as e:
                            notify_error(e)
                            return
                        dlg.close()
                        ui.notify(f"Prix mis à jour sur {n} série(s).", type="positive")
                        results.refresh()

                    with ui.row().classes("w-full justify-end"):
                        ui.button("Annuler", on_click=dlg.close).props("flat")
                        save_btn = ui.button("Enregistrer", icon="check", on_click=save).props(
                            "color=primary").mark("price-save")
                        if not store.writable:
                            save_btn.disable()
                            save_btn.tooltip("Base en lecture seule.")
                dlg.on("hide", dlg.delete)
                dlg.open()

            def on_row_click(e, cmp_df) -> None:
                row = cmp_df.loc[e.args[1]["_id"]]
                market = row["Prix marché bio (€/kg)"]
                open_price(row["Culture"], row["Variété"], None if market != market else float(market),
                           state["stage"])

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
                    "flat bordered dense hide-pagination").classes("w-full")
                t.add_slot("body-cell-prix_marche", LINK_CELL)
                t.on("rowClick", lambda e: on_row_click(e, cmp_df))
                ui.label("Clique sur une ligne pour modifier le prix de la variété."
                         ).classes("text-caption text-grey-7")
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
        switch_tab(state["tab"])
