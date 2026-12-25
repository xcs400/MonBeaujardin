"""Page Analyses : prix de vente saisis dans DBGarden comparés aux prix bio du marché (RNM).

Port de l'onglet « Prix marché bio » de l'appli Streamlit `app.py`. La lecture du site
(réseau, pause de politesse) est bloquante : elle tourne dans un thread, produit par
produit, pour garder l'interface réactive et afficher la progression.
"""
from __future__ import annotations

from monbeaujardin.core import appstate
from monbeaujardin.logic import marche
from monbeaujardin.logic import rnm
from collections import Counter

from nicegui import app, run, ui
from monbeaujardin.core.store import DBGardenError
from monbeaujardin.views.ui_kit import notify_error, page_frame, require_db
from monbeaujardin.views import views_cumul
from monbeaujardin.views.views_cumul import XLSX, fixed

COMPARE_COLUMNS = [
    {"name": "culture", "label": "Culture", "field": "culture", "align": "left"},
    {"name": "variete", "label": "Variété", "field": "variete", "align": "left"},
    {"name": "prix_dbgarden", "label": "Prix DBGarden (€/kg)", "field": "prix_dbgarden", "align": "right"},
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
    return {"basis": "base", "tol": 10,
            "stage": None, "crop": None,
            "entries": {}, "excl": {}, "conv": {}, "hist": {}, "busy": False, "fatal": None}


def render() -> None:
    """Page Analyses : Cumul et ses sous-pages (choisies dans le menu latéral)."""
    store = appstate.STORE
    with page_frame("analyses"):
        if not require_db():
            return
        with ui.row().classes("w-full items-center gap-3 no-print"):
            ui.label("Analyses").classes("text-2xl font-bold")
        box = ui.column().classes("w-full gap-2")
        years = store.harvest_years()
        with box:
            views_cumul.render(views_cumul.new_state(
                int(years[-1]) if years else None, "analysis_cumul_subtab"))


def render_market_prices() -> None:
    """Prix du marché (RNM) : construit dans le conteneur courant (onglet de Paramètres)."""
    store = appstate.STORE
    state = new_state()

    def qprices():
        try:
            return marche.dbgarden_prices(store.path, state["basis"])
        except Exception as e:                                   # base absente, fichier non DBGarden…
            raise DBGardenError(f"Impossible de lire la base : {e}") from e

    ui.label("Prix de vente saisis dans DBGarden comparés aux prix bio du marché "
             "(RNM FranceAgriMer).").classes("text-grey-7")
    try:
        qp0 = qprices()
    except DBGardenError as e:
        ui.label(str(e)).classes("text-negative p-4")
        return

    with ui.expansion("Options de calcul", icon="tune").classes("w-full no-print").props("dense"):
        ui.radio(marche.PRICE_BASES, value=state["basis"],
                 on_change=lambda e: (state.update(basis=e.value), results.refresh())
                 ).props("dense")
        ui.label("Dans DBGarden, le prix se rapporte à l'unité choisie sur la plantation. Si une "
                 "culture est saisie en g avec un prix de 3, c'est presque sûrement 3 €/kg : "
                 "garde alors « par kg ».").classes("text-caption text-grey-7")
    if qp0.empty:
        ui.label("Aucun prix de vente saisi dans DBGarden (champ « prix moyen » des plantations) : "
                 "seules les cotations du marché sont affichées.").classes("text-grey-7 p-2")

    # ------------------------------------------------------------ correspondance
    inputs: dict[str, ui.select] = {}
    priced = set(qp0["culture"])
    # ref_list("crop") serait vide (une espèce a une famille parente) : ref_options liste toutes les espèces.
    crops = sorted({*priced, *store.ref_options("crop").values(), *marche.load_mapping()},
                   key=str.casefold)
    catalog = marche.full_catalog()
    with ui.expansion("Correspondance culture DBGarden → produits RNM", icon="link",
                      value=not marche.load_mapping()).classes("w-full no-print").props("dense"):
        ui.label("Pour chaque culture, choisir un ou plusieurs produits RNM (les produits qui lui ressemblent "
                 "en premier, puis tout le catalogue fruits et légumes), ou saisir le code de la page RNM "
                 "(ex. M3027 pour rnm.franceagrimer.fr/prix?M3027) ou un nom de produit, puis valider avec "
                 "Entrée. Un produit saisi rejoint la liste dès sa première lecture. Laisser vide pour "
                 "ignorer une culture."
                 ).classes("text-caption text-grey-7")
        known = ui.label().classes("text-caption text-grey-7")
        with ui.grid(columns=2).classes("gap-x-4 gap-y-1 items-center max-w-xl"):
            for row in marche.mapping_rows(crops, priced):
                chosen = rnm.split_codes(row["code"])
                ui.label(row["culture"])
                inputs[row["culture"]] = ui.select(
                    marche.mapping_options(row["culture"], catalog, chosen), value=chosen, multiple=True,
                    with_input=True, new_value_mode="add-unique").props("dense outlined use-chips")
        ui.button("Enregistrer la correspondance", icon="save",
                  on_click=lambda: save_mapping()).props("flat no-caps")

    def codes() -> dict[str, str]:
        return {c: ", ".join(rnm.split_codes(", ".join(s.value or []))) for c, s in inputs.items()}

    def refresh_choices() -> None:
        """Après une lecture : les produits nouvellement lus rejoignent en tête les choix de chaque culture."""
        read = marche.catalog()
        known.set_text(f"{len(read)} produit(s) RNM déjà lus.")
        items = marche.full_catalog()
        for crop, select in inputs.items():
            select.set_options(marche.mapping_options(crop, items, select.value or []))

    refresh_choices()

    def save_mapping() -> None:
        try:
            marche.save_mapping(codes())
        except OSError as e:
            notify_error(DBGardenError(f"Enregistrement impossible : {e}"))
            return
        ui.notify("Correspondance enregistrée.", type="positive")

    # ------------------------------------------------------------ actions
    with ui.row().classes("w-full items-center gap-4 no-print"):
        go_btn = ui.button("Actualiser les prix du marché", icon="sync",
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
                entry = await run.io_bound(marche.fetch_entry, crop, code)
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
        refresh_choices()
        results.refresh()

    # ------------------------------------------------------------ modification d'un prix
    def open_price(crop: str, variety: str, market: float | None, stage: str | None) -> None:
        """Dialogue : prix actuel, prix du marché, nouveau prix, portée (toutes les séries ou une année)."""
        try:
            plantings = store.variety_price_plantings(crop, variety, state["basis"])
        except DBGardenError as e:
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
                except DBGardenError as e:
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
        if not row["Variété"]:                                   # cotations seules : aucun prix saisi à modifier
            ui.notify("Aucun prix de vente saisi pour cette culture.", type="warning")
            return
        market = row["Prix marché bio (€/kg)"]
        open_price(row["Culture"], row["Variété"], None if market != market else float(market),
                   state["stage"])

    # ------------------------------------------------------------ résultats
    @ui.refreshable
    def results() -> None:
        try:
            qp = qprices()
        except DBGardenError as e:
            notify_error(e)
            return
        if state["fatal"]:
            ui.label(f"Arrêt : {state['fatal']}").classes("text-negative")
        entries = state["entries"]
        fetched = marche.usable(entries)
        if not fetched:
            ui.label("Aucun relevé enregistré : clique sur « Actualiser les prix du marché » pour lire les "
                     "cotations bio.").classes("text-grey-7 p-2")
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
                  on_click=lambda: ui.download(marche.excel(cmp_df), "dbgarden_prix_marche.xlsx",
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
            for code, url in zip(rnm.split_codes(entry.code) or [""], entry.urls or [entry.url]):
                ui.link("Page RNM (prix du jour)" + (f" {code}" if len(entry.urls) > 1 else ""), url,
                        new_tab=True)
            ui.link("Historique 12 mois", marche.history_url(entry), new_tab=True)
            when = f"{entry.when:%d-%m-%Y %H:%M}" if entry.when else ""
            ui.label(f"Relevé le {when} " + ("(enregistré)" if entry.saved else "(en direct)")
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
                state["hist"][crop] = await run.io_bound(marche.fetch_history, entry)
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
                         "Historique 12 mois ».").classes("text-grey-7")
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

    # Dernière recherche enregistrée : affichée sans aucun accès réseau.
    state["entries"] = marche.saved_entries(codes())
    if oldest := min((e.when for e in state["entries"].values() if e.when), default=None):
        status.set_text(f"Dernière recherche enregistrée : relevé du {oldest:%d-%m-%Y %H:%M}.")
    results()
