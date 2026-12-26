import sqlite3
import re

from nicegui import ui
from nicegui.testing import User


def q(db, sql, *a):
    c = sqlite3.connect(db)
    try:
        return c.execute(sql, a).fetchall()
    finally:
        c.close()


def series_table(user: User):
    """Le tableau des séries du dialogue (clé de ligne planting_id)."""
    return next(t for t in user.find(kind=ui.table).elements if t.row_key == "planting_id")


def select_series(user: User, *planting_ids: int):
    """Coche des séries comme le ferait le navigateur (même chemin que l'événement 'selection')."""
    from nicegui import events
    t = series_table(user)
    for pid in planting_ids:
        t.selected.append(next(r for r in t.rows if r["planting_id"] == pid))
    for h in t._selection_handlers:
        events.handle_event(h, events.TableSelectionEventArguments(
            sender=t, client=t.client, selection=t.selected))


async def test_home_redirects_to_the_task_list(user: User, db):
    from nicegui import app
    await user.open("/")
    await user.should_see("Calendrier des tâches")
    assert next(iter(user.find(marker="tasks-tab-liste").elements)) is not None
    assert app.storage.user["tasks_tab"] == "liste"


async def test_home_always_starts_on_the_list_even_if_the_calendar_was_last_used(user: User, db):
    from nicegui import app
    await user.open("/taches")
    app.storage.user["tasks_tab"] = "calendrier"
    await user.open("/")
    await user.should_see("Calendrier des tâches")
    assert app.storage.user["tasks_tab"] == "liste"


async def test_harvests_page_lists_data(user: User, db):
    await user.open("/recoltes")
    await user.should_see("Récoltes")
    await user.should_see("36 récolte(s)")
    table = next(t for t in user.find(kind=ui.table).elements)
    assert {r["serie"] for r in table.rows} == {"Carotte — Géantes de Tilques", "Tomate — Tomate cerise GH"}


async def open_market(user: User) -> None:
    """Les prix du marché sont dans Paramètres, onglet « Prix du marché »."""
    await user.open("/parametres")
    user.find("Prix du marché").click()


async def test_navigation_has_no_seeds_page(user: User, db):
    await user.open("/recoltes")
    await user.should_not_see("Semences et plants")
    await open_market(user)
    await user.should_see("Prix de vente saisis dans DBGarden")


async def test_harvests_sidebar_has_no_cumul_entry(user: User, db):
    await user.open("/recoltes")
    await user.should_not_see(marker="harvest-tab-saisie")        # plus de sous-onglet : accès direct
    await user.should_not_see(marker="recoltes-cumul-subtab-financier")


async def test_plan_page_opens_on_default_year(user: User, db):
    await user.open("/plan")
    await user.should_see("2022")
    await user.should_see("34 série(s)")


async def test_plan_sort_persists_after_navigation(user: User, db):
    await user.open("/plan")
    pick(user, ui.select, label="Trier par").set_value("date de récolte")

    year_label = next(label for label in user.find(kind=ui.label).elements
                      if label.text.isdigit() and len(label.text) == 4)
    expected_year = int(year_label.text) + 1
    user.find(marker="plan-year-next").click()

    await user.open("/recoltes")
    await user.open("/plan")
    assert next(label for label in user.find(kind=ui.label).elements
                if label.text == str(expected_year))
    assert pick(user, ui.select, label="Trier par").value == "date de récolte"


async def test_plan_timeline_supports_horizontal_touch_scrolling(user: User, db):
    await user.open("/plan")
    timeline = next(iter(user.find(marker="plan-timeline-scroll").elements))
    assert timeline.style["touch-action"] == "pan-x pan-y"
    assert timeline.props["role"] == "region"


async def test_plan_shows_variety_images_with_bounded_row_height(user: User, db, tmp_path, monkeypatch):
    import io
    from monbeaujardin.views import views_plan
    from PIL import Image
    from monbeaujardin.logic.variety_images import ImageCatalog

    image_dir = tmp_path / "illustrations"
    image_dir.mkdir()
    image_file = io.BytesIO()
    Image.new("RGB", (2, 2), "green").save(image_file, format="PNG")
    (image_dir / "tomate.png").write_bytes(image_file.getvalue())
    catalog = ImageCatalog(tmp_path / "variety_images.json", image_dir)
    monkeypatch.setattr(views_plan, "ImageCatalog", lambda: catalog)

    await user.open("/plan")

    lines = [row for row in user.find(kind=ui.row).elements
             if any(listener.type == "click" for listener in row._event_listeners.values())]
    assert lines
    assert all(int(row.style["height"].removesuffix("px")) <= 44 for row in lines)
    floating = list(user.find(marker="plan-floating-image").elements)
    assert floating and all(f.style["position"] == "sticky" for f in floating)
    assert all(any(isinstance(e, ui.image) for e in f.descendants()) for f in floating)
    assert all(int(f.style["height"].removesuffix("px")) <= 44 for f in floating)


async def test_parcel_page_renders_tree_and_tabs(user: User, db):
    await user.open("/parcellaire")
    await user.should_see("Parcelle Centre")
    await user.should_see("Zone Bois")
    await user.should_see("Séries à placer")
    assert user.find(marker="parcel-table-calendar-header").elements
    assert user.find(marker="parcel-table-calendar-bar").elements


async def test_clicking_parcel_series_opens_series_editor(user: User, db):
    from nicegui.testing.user_interaction import UserInteraction

    await user.open("/parcellaire")
    bar = next(iter(user.find(marker="parcel-table-calendar-bar").elements))
    UserInteraction(user, {bar}, "series bar")._dispatch_event(bar, "click.stop")

    await user.should_see("Modifier la série")
    await user.should_not_see("Retirer cette série de cet emplacement ?")


async def test_parcel_calendar_position_persists_after_navigation(user: User, db):
    await user.open("/parcellaire")
    user.find(marker="parcel-year-next").click()
    selected_year = next(iter(user.find(marker="parcel-year-label").elements)).text

    await user.open("/recoltes")
    await user.open("/parcellaire")
    assert next(iter(user.find(marker="parcel-year-label").elements)).text == selected_year


async def test_parcel_page_shows_variety_images(user: User, db, monkeypatch):
    from monbeaujardin.views import views_parcellaire

    class ImageCatalogStub:
        def display_image(self, crop: str, variety: str) -> str:
            return "test.png"

    monkeypatch.setattr(views_parcellaire, "ImageCatalog", ImageCatalogStub)

    await user.open("/parcellaire")

    assert user.find(kind=ui.image).elements


async def test_search_filters_the_list(user: User, db):
    await user.open("/recoltes")
    search = next(i for i in user.find(kind=ui.input).elements if i.props.get("placeholder") == "Rechercher…")
    search.set_value("tomate")
    await user.should_see("21 récolte(s)")
    search.set_value("zzz")
    await user.should_see("Aucune récolte pour cette sélection.")


async def test_harvest_tables_show_variety_images(user: User, db, monkeypatch):
    from monbeaujardin.views import views_recoltes

    class ImageCatalogStub:
        def display_image(self, crop: str, variety: str) -> str:
            return "test.png"

    monkeypatch.setattr(views_recoltes, "ImageCatalog", ImageCatalogStub)

    await user.open("/recoltes")
    harvests = next(t for t in user.find(kind=ui.table).elements
                    if t.row_key == "harvest_id")
    assert harvests.rows and all(row["image"] == "/illustrations_potager/test.png"
                                 for row in harvests.rows)
    assert "<img" in harvests.slots["body-cell-serie"].template

    user.find("Ajouter des récoltes").click()
    series = series_table(user)
    assert series.rows and all(row["image"] == "/illustrations_potager/test.png"
                               for row in series.rows)
    assert "<img" in series.slots["body-cell-serie"].template


async def test_add_harvest_for_two_series_splits_quantity(user: User, db):
    await user.open("/recoltes")
    user.find("Ajouter des récoltes").click()
    await user.should_see("Séries")
    # « En cours » est coché : à la date par défaut, seules les séries actives sont proposées
    t = series_table(user)
    all_rows = {r["planting_id"] for r in t.rows}
    inputs = {i.props.get("label"): i for i in user.find(kind=ui.input).elements}
    inputs["Date"].set_value("12-10-2026")          # format de l'application : JJ-MM-AAAA
    t = series_table(user)
    assert {r["planting_id"] for r in t.rows} == {48, 49}
    inputs["Quantité"].set_value("3,5")
    assert "Temps de travail (HH:MM)" not in inputs      # le temps n'est plus saisi
    select_series(user, 49)
    # la liste se limite à l'espèce de la première série cochée
    assert {r["planting_id"] for r in series_table(user).rows} == {49}
    user.find("Enregistrer").click()
    last = q(db, "select date,time,quantity,planting_id from harvest order by harvest_id desc limit 1")[0]
    assert last == ("2026-10-12", "00:00", 3.5, 49)
    await user.should_see("37 récolte(s)")
    assert all_rows  # la liste « toutes séries » existait avant filtrage


async def test_validation_errors_are_shown_not_written(user: User, db):
    await user.open("/recoltes")
    user.find("Ajouter des récoltes").click()
    inputs = {i.props.get("label"): i for i in user.find(kind=ui.input).elements}
    inputs["Quantité"].set_value("abc")
    user.find("Enregistrer").click()
    assert q(db, "select count(*) from harvest")[0][0] == 36
    await user.should_see("Quantité invalide.")


async def test_edit_and_delete_harvest(user: User, db):
    await user.open("/recoltes")
    rows = next(t for t in user.find(kind=ui.table).elements).rows
    row = next(r for r in rows if r["harvest_id"] == 1)
    user.find(kind=ui.table).trigger("row-click", args=[{}, row, 0])
    await user.should_see("Modifier la récolte")
    inputs = {i.props.get("label"): i for i in user.find(kind=ui.input).elements}
    assert inputs["Quantité"].value in ("350", "350,0")
    inputs["Quantité"].set_value("360")
    user.find("Enregistrer").click()
    assert q(db, "select quantity from harvest where harvest_id=1")[0][0] == 360.0
    user.find(kind=ui.table).trigger("row-click", args=[{}, row, 0])
    user.find("Supprimer").click()          # ouvre la confirmation
    from nicegui.testing.user_interaction import UserInteraction
    confirm_btn = max(user.find("Supprimer").elements, key=lambda e: e.id)   # bouton de la confirmation
    UserInteraction(user, {confirm_btn}, "Supprimer").click()
    assert q(db, "select count(*) from harvest where harvest_id=1")[0][0] == 0


async def test_read_only_blocks_adding(user: User, db):
    from monbeaujardin.core import appstate
    appstate.set_option(read_only=True)
    await user.open("/recoltes")
    await user.should_see("Lecture seule")
    add = next(b for b in user.find(kind=ui.button).elements if getattr(b, "text", "") == "Ajouter des récoltes")
    assert not add.enabled


async def test_settings_pages_render_and_edit_referentials(user: User, db):
    await user.open("/parametres")
    await user.should_see("Base de données DBGarden")
    from monbeaujardin.core.store import EXPECTED_SCHEMA
    await user.should_see(f"Version du schéma : {EXPECTED_SCHEMA}")
    await user.should_not_see("Fournisseurs")
    await user.should_not_see("Mots-clés")
    user.find("Familles, espèces, variétés").click()
    await until(lambda: _has_grid(user))
    assert "Solanacées" in {r["family"] for r in _ref_rows(user)}
    await user.should_see("Clique sur une ligne du tableau pour modifier ses données.")
    _select_crop(user, "Tomate")
    await user.should_see("Images des variétés")
    await user.should_see("Espèce pour les images")


async def test_database_selector_shows_paths_and_keeps_default_base(
        user: User, db, tmp_path, monkeypatch):
    import shutil
    from monbeaujardin.core import appstate
    from monbeaujardin.views import views_parametres

    app_root = tmp_path / "application"
    app_root.mkdir()
    default_db = app_root / "dbgarden.db"
    shutil.copy(db, default_db)
    upload_dir = tmp_path / "upload"
    upload_dir.mkdir()
    uploaded_db = upload_dir / "xx.db"
    shutil.copy(db, uploaded_db)
    monkeypatch.setattr(views_parametres, "APP_ROOT", app_root)
    monkeypatch.setattr(views_parametres, "DEFAULT_DATABASE_PATH", default_db)
    monkeypatch.setattr(views_parametres, "DATABASE_IMPORT_DIR", upload_dir)
    appstate.init()

    await user.open("/parametres")

    selector = next(select for select in user.find(kind=ui.select).elements
                    if select.props.get("label") == "Base à utiliser")
    assert "./dbgarden.db" in selector.options
    assert str(db.resolve()) in selector.options
    assert str(uploaded_db.resolve()) in selector.options
    await user.should_see(f"Base actuelle : {db.resolve()}")
    selector.set_value(str(uploaded_db.resolve()))
    user.find(kind=ui.button, content="copier la selection").click()
    assert default_db.read_bytes() == uploaded_db.read_bytes()


async def test_species_selection_syncs_image_list_and_preview_in_variety_editor(
        user: User, db, tmp_path, monkeypatch):
    import io
    from monbeaujardin.core import appstate
    from monbeaujardin.views import views_parametres
    from PIL import Image
    from monbeaujardin.logic.variety_images import ImageCatalog

    image_dir = tmp_path / "illustrations"
    image_dir.mkdir()
    image = io.BytesIO()
    Image.new("RGB", (2, 2), "green").save(image, format="PNG")
    (image_dir / "tomate.png").write_bytes(image.getvalue())
    catalog = ImageCatalog(tmp_path / "variety_images.json", image_dir)
    monkeypatch.setattr(views_parametres, "ImageCatalog", lambda: catalog)

    await _open_plant_tab(user)
    crop_id = next(i for i, name in appstate.STORE.ref_options("crop").items()
                   if name == "Tomate")
    _select_crop(user, "Tomate")

    image_crop = next(s for s in user.find(kind=ui.select).elements
                      if s.props.get("label") == "Espèce pour les images")
    assert image_crop.value == crop_id
    varieties = appstate.STORE.ref_list("variety", crop_id)
    assert len(user.find(kind=ui.image).elements) == len(varieties)         # une vignette par variété de l'espèce

    first_variety = varieties[0]["variety"]
    _click_ref_row(user, crop="Tomate", variety=first_variety)
    user.find(marker="ref-edit-variety").click()
    await user.should_see("Modifier — variétés")
    assert len(user.find(kind=ui.image).elements) == len(varieties) + 1     # + l'aperçu du formulaire


async def test_backup_button_creates_a_copy(user: User, db):
    from monbeaujardin.core import store
    await user.open("/parametres")
    user.find("Sauvegardes").click()
    user.find("Sauvegarder maintenant").click()
    assert len(list(store.BACKUP_DIR.glob("dbgarden-*manuelle.db"))) == 1


async def test_password_protection(user: User, db, monkeypatch):
    monkeypatch.setenv("DBGARDEN_UI_PASSWORD", "secret123")
    await user.open("/recoltes")
    await user.should_see("Mot de passe")
    await user.should_not_see("36 récolte(s)")
    pwd = next(i for i in user.find(kind=ui.input).elements if i.props.get("label") == "Mot de passe")
    pwd.set_value("mauvais")
    user.find("Entrer").click()
    await user.should_not_see("36 récolte(s)")
    pwd.set_value("secret123")
    user.find("Entrer").click()
    await user.open("/recoltes")
    await user.should_see("36 récolte(s)")


# ---------------------------------------------------------------- cumul des récoltes
async def until(cond, timeout: float = 3.0):
    """Les rafraîchissements d'interface se terminent après le clic simulé : on attend le résultat.
    Pendant l'attente, un élément pas encore affiché (AssertionError, KeyError…) n'est pas une erreur."""
    import asyncio
    last: Exception | None = None
    for _ in range(int(timeout / 0.05)):
        try:
            if cond():
                return
        except (AssertionError, KeyError, IndexError, StopIteration) as e:
            last = e
        await asyncio.sleep(0.05)
    raise AssertionError(f"l'interface ne s'est pas mise à jour à temps ({last!r})")


def cumul_tables(user: User):
    return [t for t in user.find(kind=ui.table).elements if t.row_key == "_id"]


def cumul_last(user: User) -> dict:
    (t,) = cumul_tables(user)
    return t.rows[-1]


def pick(user: User, kind, **props):
    return next(e for e in user.find(kind=kind).elements
                if all(e.props.get(k) == v for k, v in props.items()))


async def open_cumul(user: User):
    await user.open("/analyses")
    await until(lambda: len(cumul_tables(user)) == 1)


async def test_cumul_subpage_shows_totals(user: User, db):
    await user.open("/recoltes")
    assert cumul_tables(user) == []                         # construit seulement à la demande
    await open_cumul(user)
    (t,) = cumul_tables(user)
    assert [r["c0"] for r in t.rows if r["_kind"] != "detail"] == [
        "Sous-total Apiacées", "Sous-total Solanacées", "TOTAL GÉNÉRAL"]
    assert t.rows[-1]["c4"] == "20,625"
    for text in ("Chiffre d'affaires", "171,36 €", "Total (kg)", "20,625"):
        await user.should_see(text)


async def test_cumul_category_and_filters(user: User, db):
    await user.open("/recoltes")
    await open_cumul(user)
    next(e for e in user.find(kind=ui.toggle).elements if "culture" in e.options).set_value("culture")
    await until(lambda: cumul_tables(user)[0].rows[1]["c0"] == "Sous-total Carotte")
    (t,) = cumul_tables(user)
    assert [r["c0"] for r in t.rows if r["_kind"] == "soustotal"] == ["Sous-total Carotte",
                                                                      "Sous-total Tomate"]
    pick(user, ui.select, label="Familles").set_value(["Apiacées"])
    await until(lambda: cumul_last(user)["c3"] == "15")
    assert cumul_last(user)["c4"] == "4,985"
    await user.should_see("14,96 €")


async def test_cumul_other_subtabs_and_period(user: User, db):
    await user.open("/recoltes")
    await open_cumul(user)
    user.find(marker="analyses-cumul-subtab-financier").click()
    await until(lambda: cumul_last(user)["c0"] == "TOTAL CONSOLIDÉ")
    assert cumul_last(user)["c6"] == "171,36"
    user.find(marker="analyses-cumul-subtab-rendement").click()
    await until(lambda: "Surface (m²)" in [c["label"] for c in cumul_tables(user)[0].columns])
    assert cumul_last(user)["c0"] == "TOTAL GÉNÉRAL"
    user.find(marker="analyses-cumul-subtab-evolution").click()
    await until(lambda: bool(user.find(kind=ui.echart).elements))
    assert set(pick(user, ui.select, label="Période").options) == {"all", 2026}


async def test_cumul_period_without_data(user: User, db):
    await user.open("/recoltes")
    await open_cumul(user)
    pick(user, ui.select, label="Période").set_value("all")
    await until(lambda: cumul_last(user)["c4"] == "20,625")


async def test_cumul_reflects_new_harvest_after_saisie(user: User, db):
    await user.open("/recoltes")
    await open_cumul(user)
    previous_total = cumul_last(user)["c4"]
    import sqlite3
    c = sqlite3.connect(db)
    c.execute("INSERT INTO harvest (date, time, quantity, planting_id) VALUES ('2026-12-10','00:05',2,49)")
    c.commit()
    c.close()
    await user.open("/analyses")
    await until(lambda: len(cumul_tables(user)) == 1 and cumul_last(user)["c4"] != previous_total)


async def test_cumul_price_basis_option(user: User, db):
    await user.open("/recoltes")
    await open_cumul(user)
    await user.should_see("171,36 €")
    next(r for r in user.find(kind=ui.radio).elements if "planting" in r.options).set_value("planting")
    await user.should_see("15\u202f111,40 €")


# ---------------------------------------------------------------- analyses : prix du marché bio
def market_tables(user: User):
    try:
        return [t for t in user.find(kind=ui.table).elements if t.row_key == "_id"]
    except AssertionError:                                       # aucun tableau affiché (pas encore de relevé)
        return []


def market_table(user: User, which: str):
    """`comparison` (une ligne par variété DBGarden) ou `detail` (variantes du légume choisi)."""
    key = "variete" if which == "comparison" else "libelle"
    return next(t for t in market_tables(user) if t.rows and key in t.rows[0])


def market_rows(user: User) -> dict:
    return {r["variete"]: r for r in market_table(user, "comparison").rows}


async def click_fetch(user: User):
    user.find(kind=ui.button, content="Actualiser les prix du marché").click()


async def test_analyses_empty_state_and_fetch(user: User, db, monkeypatch):
    from monbeaujardin.logic import rnm
    import rnm_fixtures as fx
    monkeypatch.setattr(rnm, "fetch_html", fx.fake_fetch({"carotte": fx.CARROT, "tomate": fx.TOMATO}))
    await open_market(user)
    await user.should_see("Aucun relevé enregistré")
    assert market_tables(user) == []
    await click_fetch(user)
    await until(lambda: len(market_tables(user)) == 2)          # comparaison + détail
    rows = market_rows(user)
    g = rows["Géantes de Tilques"]
    assert (g["prix_dbgarden"], g["prix_marche"], g["ecart_pct"]) == ("3,00", "2,60", "+15,4 %")
    assert g["suggestion"].startswith("⬇️") and g["url"].endswith("?carotte")
    assert rows["Ail rose"]["suggestion"] == "— pas de prix bio" and rows["Ail rose"]["url"] == ""
    assert "pommé vert (pc)" in " ".join(e.text for e in user.find(kind=ui.label).elements)
    await user.should_see("produit(s) non lus")                 # les autres cultures : page inconnue


async def test_analyses_stage_tolerance_and_exclusion(user: User, db, monkeypatch):
    from monbeaujardin.logic import rnm
    import rnm_fixtures as fx
    monkeypatch.setattr(rnm, "fetch_html", fx.fake_fetch({"carotte": fx.CARROT, "tomate": fx.TOMATO}))
    await open_market(user)
    await click_fetch(user)
    await until(lambda: len(market_tables(user)) == 2)
    pick(user, ui.select, label="Stade de référence").set_value("Expédition")
    await until(lambda: market_rows(user)["Rothild"]["prix_marche"] == "2,70")
    pick(user, ui.select, label="Légume").set_value("Carotte")
    excl = pick(user, ui.select, label="Variantes à exclure du prix de référence")
    excl.set_value(["Carotte bio sablée"])
    await until(lambda: market_rows(user)["Rothild"]["prix_marche"] == "2,40")
    detail = market_table(user, "detail")
    assert [r["dans_ref"] for r in detail.rows] == ["✓", "", ""]
    next(c for c in user.find(kind=ui.checkbox).elements
         if c.text == "Afficher aussi le conventionnel").set_value(True)
    await until(lambda: len(market_table(user, "detail").rows) == 4)
    assert market_rows(user)["Rothild"]["suggestion"] == "⬆️ à relever vers 2.40 €"      # -20,8 % > 10 %
    next(s for s in user.find(kind=ui.slider).elements).set_value(30)                     # tolérance 30 %
    await until(lambda: market_rows(user)["Rothild"]["suggestion"] == "✅ cohérent")
    assert market_rows(user)["Géantes de Tilques"]["suggestion"] == "✅ cohérent"         # +25 %
    assert market_rows(user)["Tomate cerise GH"]["suggestion"] == "— pas de prix bio"     # pas d'« Expédition »


async def test_analyses_history(user: User, db, monkeypatch):
    from monbeaujardin.logic import rnm
    import rnm_fixtures as fx
    monkeypatch.setattr(rnm, "fetch_html", fx.fake_fetch({"carotte": fx.CARROT}))
    await open_market(user)
    await click_fetch(user)
    await until(lambda: len(market_tables(user)) == 2)
    user.find(kind=ui.button, content="Charger l'historique 12 mois").click()
    await until(lambda: bool(user.find(kind=ui.echart).elements))
    series = user.find(kind=ui.echart).elements.copy().pop().options["series"]
    assert [s["name"] for s in series] == ["Carotte bio"] and series[0]["data"] == [2.1, 2.3, 2.5]


async def test_analyses_network_down_stops_early(user: User, db, monkeypatch):
    from monbeaujardin.logic import rnm
    calls = []

    def down(url):
        calls.append(url)
        raise rnm.RnmError("Connexion impossible : réseau coupé", fatal=True)
    monkeypatch.setattr(rnm, "fetch_html", down)
    await open_market(user)
    await click_fetch(user)
    await user.should_see("Arrêt : Connexion impossible : réseau coupé")
    assert len(calls) == 1                                       # inutile d'insister sur les autres


async def test_analyses_shows_the_saved_search_without_network(user: User, db, monkeypatch):
    from monbeaujardin.logic import marche, rnm
    import rnm_fixtures as fx
    monkeypatch.setattr(rnm, "fetch_html", fx.fake_fetch({"carotte": fx.CARROT}))
    marche.fetch_entry("Carotte", "carotte")                       # une recherche faite plus tôt

    def boom(*a, **k):
        raise AssertionError("accès réseau interdit")
    monkeypatch.setattr(rnm, "fetch_html", boom)
    await open_market(user)
    await user.should_see("Dernière recherche enregistrée : relevé du 08-10-2026 12:00")
    assert market_rows(user)["Géantes de Tilques"]["prix_marche"] == "2,60"
    await user.should_see("(enregistré)")


async def test_analyses_failed_refresh_keeps_the_saved_rows(user: User, db, monkeypatch):
    from monbeaujardin.logic import marche, rnm
    import rnm_fixtures as fx
    monkeypatch.setattr(rnm, "fetch_html", fx.fake_fetch({"carotte": fx.CARROT}))
    marche.fetch_entry("Carotte", "carotte")

    def down(url):
        raise rnm.RnmError("Connexion impossible : réseau coupé", fatal=True)
    monkeypatch.setattr(rnm, "fetch_html", down)
    await open_market(user)
    await click_fetch(user)
    await user.should_see("Arrêt : Connexion impossible : réseau coupé")
    assert market_rows(user)["Géantes de Tilques"]["prix_marche"] == "2,60"      # le relevé reste affiché


async def test_analyses_crop_without_price_is_listed_from_the_market(user: User, db, monkeypatch):
    from monbeaujardin.logic import marche, rnm
    import rnm_fixtures as fx
    unpriced = "Radis noir"                                         # aucune série ni prix dans la base d'essai
    monkeypatch.setattr(rnm, "fetch_html", fx.fake_fetch({"carotte": fx.CARROT, "tomate": fx.TOMATO}))
    marche.save_mapping({unpriced: "tomate"})
    await open_market(user)
    await click_fetch(user)
    await until(lambda: len(market_tables(user)) == 2)
    table = next(t for t in market_tables(user) if t.rows and "variete" in t.rows[0])
    line = next(r for r in table.rows if r["culture"] == unpriced)
    assert line["variete"] == "" and line["prix_dbgarden"] == "" and line["prix_marche"] == "6,00"
    assert line["suggestion"] == "— prix de vente non saisi"
    assert "tomate" in marche.load_snapshot()                                           # relevé enregistré


async def test_analyses_mapping_is_saved_without_losing_others(user: User, db):
    from monbeaujardin.logic import marche
    marche.MAP_FILE.write_text('{"Cultures absentes": "x"}', "utf-8")
    await open_market(user)
    sel = next(i for i in user.find(kind=ui.select).elements if i.value == ["tomate"])
    sel.set_value(["M3027", "tomate"])             # plusieurs produits pour une même culture
    user.find(kind=ui.button, content="Enregistrer la correspondance").click()
    await until(lambda: marche.load_mapping().get("Tomate") == "M3027, tomate")
    assert marche.load_mapping()["Cultures absentes"] == "x"
    assert marche.load_mapping()["Carotte"] == "carotte"


async def test_analyses_price_basis_option(user: User, db):
    await open_market(user)
    radio = next(r for r in user.find(kind=ui.radio).elements if "planting" in r.options)
    assert radio.value == "base"


async def test_analyses_without_any_price(user: User, db):
    import sqlite3
    c = sqlite3.connect(db)
    c.execute("UPDATE planting SET average_price = NULL")
    c.commit()
    c.close()
    await open_market(user)
    await user.should_see("Aucun prix de vente saisi dans DBGarden")


# ---------------------------------------------------------------- analyses : modifier un prix
def click_row(table, row_id: int):
    """Clic sur une ligne, comme l'événement 'rowClick' du navigateur."""
    from nicegui import events
    for listener in table._event_listeners.values():
        if listener.type == "rowClick":
            events.handle_event(listener.handler, events.GenericEventArguments(
                sender=table, client=table.client, args=[{}, {"_id": row_id}, 0]))
            return
    raise AssertionError("aucun gestionnaire rowClick sur le tableau")


def num(user: User, label: str):
    return next(n for n in user.find(kind=ui.number).elements if n.props.get("label") == label)


async def open_price_dialog(user: User, db, variety: str, monkeypatch):
    from monbeaujardin.logic import rnm
    import rnm_fixtures as fx
    monkeypatch.setattr(rnm, "fetch_html", fx.fake_fetch({"carotte": fx.CARROT, "tomate": fx.TOMATO}))
    await open_market(user)
    await click_fetch(user)
    await until(lambda: len(market_tables(user)) == 2)
    click_row(market_table(user, "comparison"), market_rows(user)[variety]["_id"])
    await until(lambda: num(user, "Nouveau prix (€/kg)") is not None)


async def test_analyses_edit_price_with_market_price(user: User, db, monkeypatch):
    await open_price_dialog(user, db, "Géantes de Tilques", monkeypatch)
    price = num(user, "Nouveau prix (€/kg)")
    assert price.value == 3.0                                    # prix actuel en €/kg
    for text in ("Prix de vente : Carotte · Géantes de Tilques", "3,00 €/kg", "2,60 €/kg",
                 "Marché bio (Grossistes)", "Écart avec le marché : +15,4 %", "1 série(s) modifiée(s)"):
        await user.should_see(text)
    user.find(kind=ui.button, content="Appliquer le prix du marché (2,60 €)").click()
    await until(lambda: price.value == 2.6)
    await user.should_see("Écart avec le marché : +0,0 %")
    user.find(marker="price-save").click()
    await until(lambda: q(db, "SELECT average_price FROM planting p JOIN variety v USING(variety_id) "
                              "WHERE v.variety='Géantes de Tilques'") == [(2.6,)])
    await until(lambda: market_rows(user)["Géantes de Tilques"]["prix_dbgarden"] == "2,60")
    assert market_rows(user)["Géantes de Tilques"]["suggestion"] == "✅ cohérent"


async def test_analyses_edit_price_free_value_and_year_scope(user: User, db, monkeypatch):
    from monbeaujardin.core import appstate
    appstate.STORE.save_planting({
        "crop_id": 32, "variety_id": 32, "unit_id": 1, "planting_type": 3, "dtt": 0, "dtm": 60,
        "harvest_window": 30, "length": 4, "rows": 1, "spacing_plants": 50, "average_price": 12,
        "planting_date": "2027-05-01", "locations": [], "keyword_ids": []})
    await open_price_dialog(user, db, "Tomate cerise GH", monkeypatch)
    scope = next(s for s in user.find(kind=ui.select).elements if s.props.get("label") == "Appliquer à")
    assert set(scope.options) == {"all", 2026, 2027}
    await user.should_see("2 série(s) modifiée(s)")
    await user.should_see("Ces séries ont des prix différents")
    scope.set_value(2027)
    await user.should_see("1 série(s) modifiée(s)")
    num(user, "Nouveau prix (€/kg)").set_value(11)
    user.find(marker="price-save").click()
    await until(lambda: sorted(r[0] for r in q(db, "SELECT average_price FROM planting p JOIN variety v "
                                               "USING(variety_id) WHERE v.variety='Tomate cerise GH'"))
                == [10.0, 11.0])


async def test_analyses_price_dialog_without_market_price_and_read_only(user: User, db, monkeypatch):
    from monbeaujardin.core import appstate
    appstate.STORE.read_only = True
    await open_price_dialog(user, db, "Ail rose", monkeypatch)    # aucune page RNM pour l'ail
    await user.should_see("aucun prix")
    apply_btn = next(b for b in user.find(kind=ui.button).elements
                     if (b.text or "").startswith("Appliquer le prix du marché"))
    assert not apply_btn.enabled
    assert not next(iter(user.find(marker="price-save").elements)).enabled
    assert q(db, "SELECT average_price FROM planting p JOIN variety v USING(variety_id) "
                 "WHERE v.variety='Ail rose'") == [(7.0,)]


# ---------------------------------------------------------------- formulaire de série
async def test_series_dialog_has_icons_and_a_visible_sales_group(user: User, db):
    await user.open("/plan")
    user.find(kind=ui.button, content="Nouvelle série").click()
    await until(lambda: any(n.props.get("label") == "Prix moyen" for n in user.find(kind=ui.number).elements))
    labels = {e.text for e in user.find(kind=ui.label).elements}
    assert {"Culture", "Calendrier", "Implantation", "Vente", "Emplacement"} <= labels
    for name in ("Prix moyen", "Rendement / m", "Longueur (m)"):
        field = num(user, name)
        assert any(getattr(c, "props", {}).get("name") for slot in field.slots.values() for c in slot.children), name


# ---------------------------------------------------------------- nouvelle série : prix et rendement préremplis
async def open_new_series(user: User):
    await user.open("/plan")
    user.find(kind=ui.button, content="Nouvelle série").click()
    await until(lambda: any(n.props.get("label") == "Prix moyen" for n in user.find(kind=ui.number).elements))


def note_text(user: User) -> str:
    return " ".join(e.text for e in user.find(kind=ui.label).elements
                    if e.text.startswith("Prérempli"))


def unit_value(user: User):
    return pick(user, ui.select, label="Unité").value


async def test_new_series_is_prefilled_from_the_last_known_series(user: User, db):
    await open_new_series(user)
    pick(user, ui.select, label="Espèce").set_value(4)                      # Carotte
    await until(lambda: 58 in pick(user, ui.select, label="Variété").options)
    pick(user, ui.select, label="Variété").set_value(58)                    # Rothild : 1,9 € et 1,5 par m, en kg
    await until(lambda: num(user, "Prix moyen").value == 1.9)
    assert num(user, "Rendement / m").value == 1.5 and unit_value(user) == 1
    assert note_text(user) == "Prérempli d'après Rothild (2022)."
    pick(user, ui.select, label="Variété").set_value(86)                    # Géantes : 3 €/g, pas de rendement
    await until(lambda: num(user, "Prix moyen").value == 3.0)
    assert num(user, "Rendement / m").value == 0 and unit_value(user) == 4
    assert note_text(user) == "Prérempli : prix d'après Géantes de Tilques (2026)."


async def test_prefill_never_overwrites_what_the_user_typed(user: User, db):
    await open_new_series(user)
    pick(user, ui.select, label="Espèce").set_value(4)
    await until(lambda: 58 in pick(user, ui.select, label="Variété").options)
    pick(user, ui.select, label="Variété").set_value(58)
    await until(lambda: num(user, "Prix moyen").value == 1.9)
    num(user, "Prix moyen").set_value(5)                                    # saisi à la main
    pick(user, ui.select, label="Variété").set_value(85)                    # Grelot : 1,9 € / 1,5
    await until(lambda: "Grelot" in note_text(user))
    assert num(user, "Prix moyen").value == 5                               # conservé
    assert num(user, "Rendement / m").value == 1.5
    assert note_text(user) == "Prérempli : rendement d'après Grelot \"Marché de Paris\" (2022)."


async def test_prefill_resets_untouched_fields_when_nothing_is_known(user: User, db):
    await open_new_series(user)
    pick(user, ui.select, label="Espèce").set_value(4)
    await until(lambda: 58 in pick(user, ui.select, label="Variété").options)
    pick(user, ui.select, label="Variété").set_value(58)
    await until(lambda: num(user, "Prix moyen").value == 1.9)
    pick(user, ui.select, label="Espèce").set_value(5)                      # Céleri : aucune série
    await until(lambda: num(user, "Prix moyen").value == 0)
    assert num(user, "Rendement / m").value == 0 and unit_value(user) is None and note_text(user) == ""


def click_plan_line(user: User, text: str):
    """Clic sur la ligne d'une série du plan (la ligne, pas son libellé)."""
    from nicegui import events
    for row in user.find(kind=ui.row).elements:
        label = " ".join(getattr(c, "text", "") or "" for c in row.default_slot.children)
        if text in label:
            for listener in row._event_listeners.values():
                if listener.type == "click":
                    events.handle_event(listener.handler, events.GenericEventArguments(
                        sender=row, client=row.client, args={}))
                    return
    raise AssertionError(f"ligne « {text} » introuvable")


async def test_editing_a_series_keeps_its_own_values(user: User, db):
    await user.open("/plan")                                                # année 2022 : Rio Grande (3 € / 5)
    click_plan_line(user, "Tomate — Rio Grande")
    await until(lambda: any(n.props.get("label") == "Prix moyen" for n in user.find(kind=ui.number).elements))
    assert num(user, "Prix moyen").value == 3 and num(user, "Rendement / m").value == 5
    pick(user, ui.select, label="Variété").set_value(32)                    # Tomate cerise GH : 10 € ailleurs
    await until(lambda: pick(user, ui.select, label="Variété").value == 32)
    assert num(user, "Prix moyen").value == 3                               # en modification : aucun préremplissage
    assert note_text(user) == ""


# ---------------------------------------------------------------- nouvelle série : calendrier et implantation
def type_select_el(user: User):
    return next(r for r in user.find(kind=ui.radio).elements if set(r.options) == {1, 2, 3})


def culture_values(user: User) -> dict:
    try:
        dtt = num(user, "Jours pépinière").value          # visible seulement pour « Mes plants »
    except Exception:
        dtt = None
    return {"type": type_select_el(user).value,
            "dtt": dtt, "dtm": num(user, "Jours jusqu'à récolte").value,
            "window": num(user, "Fenêtre récolte (j)").value, "rows": num(user, "Rangs").value,
            "spacing": num(user, "Esp. rang (cm)").value, "seeds": num(user, "Graines / trou").value}


async def pick_variety(user: User, crop_id: int, variety_id: int):
    pick(user, ui.select, label="Espèce").set_value(crop_id)
    await until(lambda: variety_id in pick(user, ui.select, label="Variété").options)
    pick(user, ui.select, label="Variété").set_value(variety_id)


async def test_new_series_calendar_and_layout_are_prefilled(user: User, db):
    await open_new_series(user)
    await pick_variety(user, 4, 58)                                         # Rothild : semis direct
    await until(lambda: num(user, "Jours jusqu'à récolte").value == 89)
    assert culture_values(user) == {"type": 1, "dtt": None, "dtm": 89, "window": 31, "rows": 2,
                                    "spacing": 5, "seeds": 1}
    assert any(e.text == "Calendrier et implantation préremplis d'après Rothild (2022)."
               for e in user.find(kind=ui.label).elements)
    await pick_variety(user, 29, 34)                                        # Black beauty : Mes plants
    await until(lambda: type_select_el(user).value == 2)
    assert culture_values(user) == {"type": 2, "dtt": 75, "dtm": 78, "window": 60, "rows": 1,
                                    "spacing": 80, "seeds": 3}


async def test_choosing_the_type_restricts_the_prefill_and_keeps_typed_values(user: User, db):
    await open_new_series(user)
    await pick_variety(user, 29, 34)
    await until(lambda: num(user, "Jours jusqu'à récolte").value == 78)
    type_select_el(user).set_value(1)                                       # semis direct : aucune série connue
    await until(lambda: num(user, "Jours jusqu'à récolte").value == 0)
    assert culture_values(user)["type"] == 1 and culture_values(user)["spacing"] == 0
    num(user, "Jours jusqu'à récolte").set_value(70)                        # saisi à la main
    type_select_el(user).set_value(2)                                       # retour au plant : le reste revient
    await until(lambda: num(user, "Esp. rang (cm)").value == 80)
    assert num(user, "Jours jusqu'à récolte").value == 70                   # la saisie est conservée
    assert num(user, "Jours pépinière").value == 75


async def test_editing_keeps_calendar_and_layout(user: User, db):
    await user.open("/plan")
    click_plan_line(user, "Tomate — Rio Grande")                            # Mes plants : 76 j, fenêtre 107
    await until(lambda: any(n.props.get("label") == "Prix moyen" for n in user.find(kind=ui.number).elements))
    before = culture_values(user)
    assert before["dtm"] == 76 and before["window"] == 107 and before["rows"] == 2
    pick(user, ui.select, label="Variété").set_value(32)                    # Tomate cerise GH : 63 j
    await until(lambda: pick(user, ui.select, label="Variété").value == 32)
    assert culture_values(user) == before


# ---------------------------------------------------------------- calendrier des tâches
def open_week(user: User, year: int, week: int):
    nums = list(user.find(kind=ui.number).elements)          # ensemble non ordonné : on trie par `max`
    week_in = next(n for n in nums if n.props.get("max") == 53)
    year_in = next(n for n in nums if n.props.get("max") == 2200)
    year_in.set_value(year)
    week_in.set_value(week)


async def test_tasks_page_lists_week_and_marks_done(user: User, db):
    await user.open("/taches")
    await user.should_see("Calendrier des tâches")
    open_week(user, 2022, 19)
    await user.should_see("Planter")
    assert q(db, "SELECT COUNT(*) FROM task WHERE completed_date IS NOT NULL")[0][0] == 0
    user.find(kind=ui.button, content="error").click()      # tâche passée = en retard
    assert q(db, "SELECT COUNT(*) FROM task WHERE completed_date IS NOT NULL")[0][0] == 1


async def test_tasks_shift_and_filter(user: User, db):
    from datetime import date as _d, timedelta as _td
    await user.open("/taches")
    open_week(user, 2022, 19)
    before = dict(q(db, "SELECT task_id, assigned_date FROM task"))
    user.find(kind=ui.button, content="+7").click()
    after = dict(q(db, "SELECT task_id, assigned_date FROM task"))
    moved = [t for t in before if before[t] != after[t]]
    assert len(moved) >= 1
    assert after[moved[0]] == (_d.fromisoformat(before[moved[0]]) + _td(days=7)).isoformat()
    search = next(i for i in user.find(kind=ui.input).elements
                  if str(i.props.get("placeholder", "")).startswith("Rechercher"))
    search.set_value("zzzzz")
    await user.should_see("Aucune tâche pour cette sélection.")


async def test_tasks_add_dialog_creates_a_task(user: User, db):
    await user.open("/taches")
    user.find(content="Ajouter une tâche").click()
    await user.should_see("Enregistrer")
    pid = q(db, "SELECT planting_id FROM planting_view ORDER BY planting_id LIMIT 1")[0][0]
    select_series(user, pid)
    before = q(db, "SELECT COUNT(*) FROM task")[0][0]
    user.find(content="Enregistrer").click()
    assert q(db, "SELECT COUNT(*) FROM task")[0][0] == before + 1
    assert q(db, "SELECT COUNT(*) FROM planting_task WHERE planting_id=? "
                 "AND task_id=(SELECT MAX(task_id) FROM task)", pid)[0][0] == 1


async def test_tasks_add_dialog_requires_a_target(user: User, db):
    await user.open("/taches")
    user.find(content="Ajouter une tâche").click()
    await user.should_see("Enregistrer")
    before = q(db, "SELECT COUNT(*) FROM task")[0][0]
    user.find(content="Enregistrer").click()
    await user.should_see("au moins une série")
    assert q(db, "SELECT COUNT(*) FROM task")[0][0] == before


async def test_tasks_read_only_blocks_the_dialog(user: User, db):
    from monbeaujardin.core import appstate
    appstate.init()
    appstate.STORE.read_only = True
    await user.open("/taches")
    user.find(content="Ajouter une tâche").click()
    await user.should_not_see("Enregistrer")


async def test_tasks_are_grouped_by_nature(user: User, db):
    await user.open("/taches")
    open_week(user, 2022, 19)          # semaine avec semis direct, semis en pépinière et plantation
    await user.should_see("Planter")
    labels = sorted(user.find(kind=ui.label).elements, key=lambda e: e.id)   # ordre de création = d'affichage
    heads = [l.text for l in labels if "text-green-9" in l.classes]
    assert heads == ["Semis direct", "Semis en pépinière", "Planter"]


# ---------------------------------------------------------------- analyses : sous-page Cumul
async def test_analyses_has_a_cumul_subpage(user: User, db):
    await user.open("/analyses")
    await user.should_see("Cumul")                          # sous-items directement dépliés
    await user.should_see("Familles")
    await user.should_see("Options de calcul")
    await user.should_not_see(marker="analyses-market-link")


async def test_market_prices_moved_to_settings(user: User, db):
    await user.open("/parametres")
    user.find("Prix du marché").click()
    await user.should_see("Prix de vente saisis dans DBGarden")


async def test_parcel_has_no_season_selector_and_has_occupation_strips(user: User, db):
    await user.open("/parcellaire")
    await user.should_not_see(marker="parcel-season-next")
    assert len(user.find(marker="parcel-occupation-strip").elements) > 0


async def test_plan_labels_and_bars_scroll_together(user: User, db):
    await user.open("/plan")
    scroller = next(iter(user.find(marker="plan-timeline-scroll").elements))
    inner = list(scroller.descendants())
    labels = [e for e in inner if isinstance(e, ui.row)
              and any(l.type == "click" for l in e._event_listeners.values())]
    assert labels, "les libellés doivent être dans le conteneur qui défile"
    assert any(isinstance(e, ui.html) and "<svg" in e.content for e in inner), "barres dans le même conteneur"
    assert "overflow-x-auto" in scroller.classes


# ---------------------------------------------------------------- plan de culture : onglet Tableur
async def test_plan_sheet_tab_lists_the_same_series_as_the_calendar(user: User, db):
    from monbeaujardin.core import appstate
    await user.open("/plan")
    store = appstate.STORE
    year = next(int(l.text) for l in user.find(kind=ui.label).elements
                if l.text.isdigit() and len(l.text) == 4)
    expected = [r for r in store.list_plan(year) if not r.get("finished")]
    assert expected
    user.find(marker="plan-tab-tableur").click()
    await user.should_see("Excel (.xlsx)")
    table = next(iter(user.find(marker="plan-sheet").elements))
    assert len(table.rows) == len(expected)
    assert {r["planting_id"] for r in table.rows} == {r["planting_id"] for r in expected}
    assert table.columns[0]["name"] == "image"                       # image en 1re colonne
    assert [c["label"] for c in table.columns][1:3] == ["Culture", "Variété"]
    assert any(re.fullmatch(r"\d{2}-\d{2}-\d{4}", r["planting_date__fr"]) for r in table.rows)   # JJ-MM-AAAA
    assert all(r["planting_week__fr"].startswith("S") for r in table.rows if r["planting_date"])
    names = [c["name"] for c in table.columns]
    assert names.index("planting_week") == names.index("planting_date") + 1
    user.find(marker="plan-tab-calendrier").click()


async def test_plan_sheet_filters_and_columns_apply(user: User, db):
    await user.open("/plan")
    user.find(marker="plan-tab-tableur").click()
    await user.should_see("Excel (.xlsx)")
    n_all = len(next(iter(user.find(marker="plan-sheet").elements)).rows)
    search = next(i for i in user.find(kind=ui.input).elements
                  if str(i.props.get("placeholder", "")).startswith("Rechercher"))
    first_crop = next(iter(user.find(marker="plan-sheet").elements)).rows[0]["crop"]
    sheet = lambda: next(iter(user.find(marker="plan-sheet").elements))
    search.set_value(first_crop)
    await until(lambda: len(sheet().rows) < n_all)
    assert sheet().rows and all(first_crop in r["crop__fr"] for r in sheet().rows)
    user.find(marker="plan-sheet-column-settings-toggle").click()
    pick(user, ui.select, label="Colonnes").set_value(["crop", "dtm"])
    await until(lambda: [c["name"] for c in sheet().columns] == ["image", "crop", "dtm"])


async def test_plan_sheet_row_click_opens_the_series_dialog(user: User, db):
    await user.open("/plan")
    user.find(marker="plan-tab-tableur").click()
    await user.should_see("Excel (.xlsx)")
    table = next(iter(user.find(marker="plan-sheet").elements))
    user.find(marker="plan-sheet").trigger("rowclick", table.rows[0]["planting_id"])
    await user.should_see("Modifier la série")


async def test_plan_sheet_shows_variety_images_in_first_column(user: User, db, monkeypatch):
    from monbeaujardin.views import views_plan

    class ImageCatalogStub:
        def display_image(self, crop: str, variety: str):
            return None if crop == "Ail" else "test image.png"

    monkeypatch.setattr(views_plan, "ImageCatalog", ImageCatalogStub)
    await user.open("/plan")
    user.find(marker="plan-tab-tableur").click()
    await user.should_see("Excel (.xlsx)")
    table = next(iter(user.find(marker="plan-sheet").elements))
    assert table.columns[0]["name"] == "image" and table.columns[0]["sortable"] is False
    assert all(r["image"] == "/illustrations_potager/test%20image.png" for r in table.rows if r["crop"] != "Ail")
    assert all(r["image"] is None for r in table.rows if r["crop"] == "Ail")
    assert "<img" in table.slots["body"].template and "plan-sheet-img" in table.columns[0]["classes"]


async def test_plan_sheet_resets_old_saved_columns_to_include_weeks(user: User, db):
    from nicegui import app
    await user.open("/plan")
    app.storage.user["plan_sheet_columns"] = ["crop", "planting_date"]       # préférence d'avant les semaines
    app.storage.user.pop("plan_sheet_columns_version", None)
    await user.open("/plan")
    user.find(marker="plan-tab-tableur").click()
    await user.should_see("Excel (.xlsx)")
    names = [c["name"] for c in next(iter(user.find(marker="plan-sheet").elements)).columns]
    assert "planting_week" in names and "sowing_week" in names


# ---------------------------------------------------------------- calendrier des tâches : onglet Calendrier
def planned_today(db, *specs):
    """Crée des tâches planifiées aujourd'hui (type, indices de séries) : indépendant du contenu de la base."""
    from datetime import date as _d
    from monbeaujardin.core.store import Store
    store = Store(db)
    pids = [r[0] for r in q(db, "SELECT planting_id FROM planting ORDER BY planting_id LIMIT 4")]
    return [store.save_task({"task_type_id": tid, "assigned_date": _d.today().isoformat(),
                             "planting_ids": [pids[i] for i in idx]}) for tid, idx in specs]


def cal_entries(user: User) -> dict[int, ui.element]:
    try:
        return {int(e.props["data-task-id"]): e for e in user.find(marker="task-cal-entry").elements}
    except AssertionError:                                   # aucune tâche affichée sur la période
        return {}


async def test_tasks_list_rows_do_not_repeat_the_group_type(user: User, db):
    type_name = q(db, "SELECT type FROM task_type WHERE task_type_id=6")[0][0]
    planned_today(db, (6, [0]))
    await user.open("/taches")
    await user.should_see(type_name)
    labels = [l.text for l in user.find(kind=ui.label).elements]
    assert labels.count(type_name) == 1                                    # l'en-tête de groupe, une seule fois
    assert not any(t.startswith(f"{type_name} ·") or t.startswith(f"{type_name} (") for t in labels)


async def test_tasks_calendar_tab_shows_only_planned_tasks_with_icons_and_legend(user: User, db, monkeypatch):
    from datetime import date as _d
    from monbeaujardin.core.store import Store
    from monbeaujardin.logic.task_logic import calendar_range, planned_by_day
    from monbeaujardin.views import views_plan

    class ImageCatalogStub:
        def display_image(self, crop: str, variety: str):
            return "photo.png"

    monkeypatch.setattr(views_plan, "ImageCatalog", ImageCatalogStub)
    t_water, t_sow, t_done = planned_today(db, (6, [0]), (1, [1, 2]), (6, [3]))
    today = _d.today().isoformat()
    Store(db).set_task_done(t_done, today)
    await user.open("/taches")
    user.find(marker="tasks-tab-calendrier").click()
    await user.should_see("Légende")
    entries = cal_entries(user)
    assert t_water in entries and t_sow in entries and t_done not in entries       # la tâche faite n'apparaît pas
    start, end = calendar_range("week", today)
    expected = {t["task_id"] for items in planned_by_day(Store(db).list_tasks(start, end), start, end).values()
                for t in items}
    assert set(entries) == expected
    descendants = list(entries[t_sow].descendants())
    assert any(isinstance(e, ui.image) for e in descendants)                        # photo du légume
    assert [e.props["name"] for e in descendants if isinstance(e, ui.icon)] == ["grain"]   # icône du type
    legend = next(iter(user.find(marker="task-cal-legend").elements))
    assert {"water_drop", "grain"} <= {e.props["name"] for e in legend.descendants() if isinstance(e, ui.icon)}


async def test_tasks_calendar_month_view_and_navigation(user: User, db):
    from datetime import date as _d
    (tid,) = planned_today(db, (6, [0]))
    await user.open("/taches")
    user.find(marker="tasks-tab-calendrier").click()
    await user.should_see("Légende")
    next(iter(user.find(marker="task-cal-mode").elements)).set_value("month")
    await until(lambda: len(list(user.find(marker="task-cal-day").elements)) >= 28)
    days = {e.props["data-day"] for e in user.find(marker="task-cal-day").elements}
    assert _d.today().isoformat() in days and len(days) % 7 == 0
    assert tid in cal_entries(user)
    for _ in range(2):                                   # deux mois plus tard : la tâche d'aujourd'hui n'y est plus
        user.find(marker="task-cal-next").click()
    await until(lambda: tid not in cal_entries(user))
    user.find(marker="task-cal-prev").click()
    user.find(marker="task-cal-prev").click()
    await until(lambda: tid in cal_entries(user))


async def test_tasks_calendar_position_persists_after_navigation_and_refresh(user: User, db):
    from nicegui import app

    await user.open("/taches")
    app.storage.user.pop("tasks_calendar", None)
    user.find(marker="tasks-tab-calendrier").click()
    await until(lambda: user.find(marker="task-cal-mode").elements)
    toggle = next(iter(user.find(marker="task-cal-mode").elements))
    toggle.set_value("month")
    await until(lambda: len(user.find(marker="task-cal-day").elements) >= 28)
    previous_days = {
        element.props["data-day"] for element in user.find(marker="task-cal-day").elements
    }
    user.find(marker="task-cal-next").click()
    await until(lambda: {element.props["data-day"]
                         for element in user.find(marker="task-cal-day").elements} != previous_days)
    expected_days = {
        element.props["data-day"] for element in user.find(marker="task-cal-day").elements
    }
    assert app.storage.user["tasks_calendar"]["mode"] == "month"

    await user.open("/recoltes")
    await user.open("/taches")
    user.find(marker="tasks-tab-calendrier").click()
    await until(lambda: user.find(marker="task-cal-mode").elements)
    await until(lambda: len(user.find(marker="task-cal-day").elements) >= 28)
    actual_days = {
        element.props["data-day"] for element in user.find(marker="task-cal-day").elements
    }
    assert actual_days == expected_days, (app.storage.user.get("tasks_calendar"),
                                           expected_days, actual_days)
    assert next(iter(user.find(marker="task-cal-mode").elements)).value == "month"
    app.storage.user.pop("tasks_calendar", None)


async def test_tasks_calendar_entry_opens_the_dialog_on_single_click(user: User, db):
    (tid,) = planned_today(db, (6, [0]))
    await user.open("/taches")
    user.find(marker="tasks-tab-calendrier").click()
    await user.should_see("Légende")
    user.find(marker="task-cal-entry").click()                       # simple clic = ouvrir la boîte
    await user.should_see("Modifier la tâche")


def entry_ids_on(user: User, day: str) -> set[int]:
    cell = next(iter(user.find(marker=f"task-cal-day-{day}").elements))
    return {int(e.props["data-task-id"]) for e in cell.descendants() if "data-task-id" in e.props}


def other_day_this_week(today):
    from datetime import timedelta as _td
    return today + _td(days=1) if today.weekday() < 6 else today - _td(days=1)


async def test_tasks_calendar_drag_and_drop_moves_the_task_date(user: User, db):
    from datetime import date as _d
    today = _d.today()
    target = other_day_this_week(today).isoformat()
    (tid,) = planned_today(db, (6, [0]))
    await user.open("/taches")
    user.find(marker="tasks-tab-calendrier").click()
    await user.should_see("Légende")
    entry = cal_entries(user)[tid]
    assert entry.props.get("draggable") in (True, "true")                           # glissable
    assert tid in entry_ids_on(user, today.isoformat())
    user.find(marker=f"task-cal-day-{target}").trigger("drop", str(tid))            # dépôt sur un autre jour
    await until(lambda: q(db, "SELECT assigned_date FROM task WHERE task_id=?", tid)[0][0] == target)
    await until(lambda: tid in entry_ids_on(user, target) and tid not in entry_ids_on(user, today.isoformat()))


async def test_tasks_calendar_drop_on_same_day_or_garbage_changes_nothing(user: User, db):
    from datetime import date as _d
    today = _d.today().isoformat()
    other = other_day_this_week(_d.today()).isoformat()
    (tid,) = planned_today(db, (6, [0]))
    await user.open("/taches")
    user.find(marker="tasks-tab-calendrier").click()
    await user.should_see("Légende")
    for day, payload in ((today, str(tid)), (other, "pas un nombre"), (other, "")):
        user.find(marker=f"task-cal-day-{day}").trigger("drop", payload)
    assert q(db, "SELECT assigned_date FROM task WHERE task_id=?", tid)[0][0] == today


async def test_tasks_calendar_drop_is_refused_when_read_only(user: User, db):
    from datetime import date as _d
    from monbeaujardin.core import appstate
    today = _d.today().isoformat()
    other = other_day_this_week(_d.today()).isoformat()
    (tid,) = planned_today(db, (6, [0]))
    await user.open("/taches")
    appstate.STORE.read_only = True
    user.find(marker="tasks-tab-calendrier").click()
    await user.should_see("Légende")
    user.find(marker=f"task-cal-day-{other}").trigger("drop", str(tid))
    assert q(db, "SELECT assigned_date FROM task WHERE task_id=?", tid)[0][0] == today


# ---------------------------------------------------------------- boîte des tâches : onglets Séries / Emplacements
def location_table(user: User):
    return next(t for t in user.find(kind=ui.table).elements if t.props.get("row-key") == "location_id")


def select_locations(user: User, *location_ids: int):
    from nicegui import events
    t = location_table(user)
    for lid in location_ids:
        t.selected.append(next(r for r in t.rows if r["location_id"] == lid))
    for h in t._selection_handlers:
        events.handle_event(h, events.TableSelectionEventArguments(
            sender=t, client=t.client, selection=t.selected))


async def test_task_dialog_lists_every_location_and_saves_a_location_task(user: User, db):
    from monbeaujardin.core.store import Store
    await user.open("/taches")
    user.find(content="Ajouter une tâche").click()
    await user.should_see("Enregistrer")
    # onglets Séries / Emplacements, et calendrier flottant sur les deux dates
    assert {t.props["name"] for t in user.find(kind=ui.tab).elements} == {"series", "location"}
    assert len(user.find(kind=ui.date).elements) == 2
    # toutes les parcelles, y compris celles qui contiennent d'autres emplacements
    all_ids = {r["location_id"] for r in Store(db).list_locations()}
    assert {r["location_id"] for r in location_table(user).rows} == all_ids
    assert any(not r["is_leaf"] for r in Store(db).list_locations())

    next(iter(user.find(kind=ui.tabs).elements)).set_value("location")
    parent = next(r["location_id"] for r in Store(db).list_locations() if not r["is_leaf"])
    select_locations(user, parent)
    before = q(db, "SELECT COUNT(*) FROM task")[0][0]
    user.find(content="Enregistrer").click()
    assert q(db, "SELECT COUNT(*) FROM task")[0][0] == before + 1
    new_task = q(db, "SELECT MAX(task_id) FROM task")[0][0]
    assert q(db, "SELECT location_id FROM location_task WHERE task_id=?", new_task) == [(parent,)]
    assert q(db, "SELECT COUNT(*) FROM planting_task WHERE task_id=?", new_task)[0][0] == 0


async def test_task_dialog_location_tab_requires_a_location(user: User, db):
    await user.open("/taches")
    user.find(content="Ajouter une tâche").click()
    await user.should_see("Enregistrer")
    next(iter(user.find(kind=ui.tabs).elements)).set_value("location")
    before = q(db, "SELECT COUNT(*) FROM task")[0][0]
    user.find(content="Enregistrer").click()
    await user.should_see("au moins une série")
    assert q(db, "SELECT COUNT(*) FROM task")[0][0] == before


async def test_editing_a_location_task_keeps_its_location_and_locks_the_other_tab(user: User, db):
    from datetime import date as _d
    from monbeaujardin.core.store import Store
    lid = Store(db).list_locations()[0]["location_id"]
    tid = Store(db).save_task({"task_type_id": 10, "assigned_date": _d.today().isoformat(),
                               "location_ids": [lid]})
    await user.open("/taches")
    user.find(marker="tasks-tab-calendrier").click()
    await until(lambda: user.find(marker="task-cal-entry").elements)
    user.find(marker="task-cal-entry").click()
    await user.should_see("Modifier la tâche")
    assert next(iter(user.find(kind=ui.tabs).elements)).value == "location"
    series_tab = next(t for t in user.find(kind=ui.tab).elements if t.props["name"] == "series")
    assert "disable" in series_tab.props
    assert [r["location_id"] for r in location_table(user).selected] == [lid]
    user.find(content="Enregistrer").click()
    assert q(db, "SELECT location_id FROM location_task WHERE task_id=?", tid) == [(lid,)]


# ---------------------------------------------------------------- Paramètres → User : mot de passe
async def login(user: User, password: str):
    pwd = next(i for i in user.find(kind=ui.input).elements if i.props.get("label") == "Mot de passe")
    pwd.set_value(password)
    user.find("Entrer").click()


def protect_box(user: User):
    return next(c for c in user.find(kind=ui.checkbox).elements
                if c.text == "Protéger l'application par un mot de passe")


async def open_user_tab(user: User):
    await user.open("/parametres")
    next(iter(user.find(kind=ui.tabs).elements)).set_value("User")
    await user.should_see("Protéger l'application par un mot de passe")


async def test_user_tab_explains_there_is_no_username(user: User, db, monkeypatch):
    monkeypatch.setenv("DBGARDEN_UI_PASSWORD", "initial")
    await user.open("/parametres")
    await login(user, "initial")
    await open_user_tab(user)
    await user.should_see("mono-utilisateur")
    await user.should_see("Protéger l'application par un mot de passe")


async def test_user_tab_changes_the_password(user: User, db, monkeypatch):
    from monbeaujardin.core import auth
    monkeypatch.setenv("DBGARDEN_UI_PASSWORD", "initial")
    await user.open("/parametres")
    await login(user, "initial")
    await open_user_tab(user)

    def field(label):
        return next(i for i in user.find(kind=ui.input).elements if i.props.get("label") == label)

    field("Mot de passe actuel").set_value("faux")
    field("Nouveau mot de passe").set_value("nouveau1")
    field("Confirmer le nouveau mot de passe").set_value("nouveau1")
    user.find("Enregistrer").click()
    await user.should_see("Le mot de passe actuel est incorrect.")
    assert auth.check("initial")

    field("Mot de passe actuel").set_value("initial")
    field("Confirmer le nouveau mot de passe").set_value("different")
    user.find("Enregistrer").click()
    await user.should_see("pas identiques")
    assert auth.check("initial")

    field("Confirmer le nouveau mot de passe").set_value("nouveau1")
    user.find("Enregistrer").click()
    await until(lambda: auth.check("nouveau1"))
    assert not auth.check("initial")
    await user.open("/taches")                                 # la session courante reste ouverte
    await user.should_see("Calendrier des tâches")


async def test_user_tab_refuses_a_too_short_password(user: User, db, monkeypatch):
    from monbeaujardin.core import auth
    monkeypatch.delenv("DBGARDEN_UI_PASSWORD", raising=False)
    await open_user_tab(user)
    next(i for i in user.find(kind=ui.input).elements
         if i.props.get("label") == "Nouveau mot de passe").set_value("abc")
    next(i for i in user.find(kind=ui.input).elements
         if i.props.get("label") == "Confirmer le nouveau mot de passe").set_value("abc")
    user.find("Enregistrer").click()
    await user.should_see("au moins")
    assert not auth.has_password()


async def test_unchecking_the_box_lets_the_app_start_without_login(user: User, db, monkeypatch):
    from monbeaujardin.core import auth
    monkeypatch.setenv("DBGARDEN_UI_PASSWORD", "initial")
    await user.open("/parametres")
    await login(user, "initial")
    await open_user_tab(user)
    box = protect_box(user)
    assert box.value is True
    box.set_value(False)
    await until(lambda: not auth.enabled())
    assert not auth.required()
    await user.should_see("Mot de passe désactivé")            # avertissement affiché
    # une session toute neuve (sans connexion préalable) arrive directement sur la liste des tâches
    from nicegui import app
    app.storage.user.pop("auth", None)
    await user.open("/")
    await user.should_see("Calendrier des tâches")
    await user.should_not_see("Entrer")


async def test_checking_the_box_again_requires_a_password(user: User, db, monkeypatch):
    from monbeaujardin.core import auth
    monkeypatch.delenv("DBGARDEN_UI_PASSWORD", raising=False)
    auth.set_enabled(False)
    await open_user_tab(user)
    box = protect_box(user)
    box.set_value(True)
    await user.should_see("Choisis d'abord un mot de passe")
    assert not auth.enabled() and box.value is False


# ---------------------------------------------------------------- format unique des dates : JJ-MM-AAAA
DATE_FR = re.compile(r"\d{2}-\d{2}-\d{4}")


async def test_harvest_date_field_is_prefilled_and_listed_as_dd_mm_yyyy(user: User, db):
    from datetime import date
    await user.open("/recoltes")
    await until(lambda: any(t.row_key == "harvest_id" for t in user.find(kind=ui.table).elements))
    harvests = next(t for t in user.find(kind=ui.table).elements if t.row_key == "harvest_id")
    assert harvests.rows and all(DATE_FR.fullmatch(r["date_txt"]) for r in harvests.rows)
    user.find("Ajouter des récoltes").click()
    await user.should_see("Séries")
    field = pick(user, ui.input, label="Date")
    assert field.value == date.today().strftime("%d-%m-%Y")      # jamais 2026-12-31
    assert field.props["placeholder"] == "JJ-MM-AAAA"
    assert field.iso == date.today().isoformat()                 # la base reçoit toujours de l'ISO


async def test_series_dialog_dates_are_dd_mm_yyyy_and_week_shortcut_still_works(user: User, db):
    from datetime import date
    await open_new_series(user)
    planting = pick(user, ui.input, label="Date de plantation")
    assert planting.value == date.today().strftime("%d-%m-%Y")
    planting.set_value("31-12-2026")
    await until(lambda: DATE_FR.fullmatch(pick(user, ui.input, label="Début récolte").value.split(" · ")[0]))
    for label in ("Début récolte", "Fin récolte"):               # champs calculés : même format
        assert DATE_FR.fullmatch(pick(user, ui.input, label=label).value.split(" · ")[0]), label
    assert planting.iso == "2026-12-31"
    planting.set_value("S41")                                    # raccourci semaine → lundi de la semaine 41
    await until(lambda: DATE_FR.fullmatch(planting.value))
    assert planting.iso == date.fromisocalendar(2026, 41, 1).isoformat()
    assert planting.value == date.fromisocalendar(2026, 41, 1).strftime("%d-%m-%Y")


async def test_series_end_date_of_perennial_uses_the_same_field(user: User, db):
    await open_new_series(user)
    next(c for c in user.find(kind=ui.checkbox).elements if c.text == "Plante pérenne").set_value(True)   # visible si coché
    end = pick(user, ui.input, label="Date de fin")
    assert type(end).__name__ == "DateInput"                     # même composant partout
    assert end.props.get("type") != "date"                       # plus de champ natif du navigateur
    end.set_value("15/06/2028")                                  # les séparateurs usuels sont acceptés
    assert end.iso == "2028-06-15"
    end.set_value("")
    assert end.iso == ""


async def test_task_form_dates_are_dd_mm_yyyy_and_saved_as_iso(user: User, db):
    await user.open("/taches")
    user.find(content="Ajouter une tâche").click()
    await user.should_see("Enregistrer")
    due = pick(user, ui.input, label="Date prévue")
    done = pick(user, ui.input, label="Date de réalisation (vide = à faire)")
    assert type(due).__name__ == type(done).__name__ == "DateInput"
    assert DATE_FR.fullmatch(due.value)                          # préremplie en JJ-MM-AAAA
    assert done.value in ("", None) and done.iso == ""
    due.set_value("01-03-2027")                                  # saisie au format de l'application
    done.set_value("02-03-2027")
    pid = q(db, "SELECT planting_id FROM planting_view ORDER BY planting_id LIMIT 1")[0][0]
    select_series(user, pid)
    user.find(content="Enregistrer").click()
    assert q(db, "SELECT assigned_date, completed_date FROM task ORDER BY task_id DESC LIMIT 1") == \
        [("2027-03-01", "2027-03-02")]                           # la base garde l'ISO


# ---------------------------------------------------------------- Paramètres : filtre « utilisés » + calendrier de référence
def _grid(user: User):
    return next(iter(user.find(kind=ui.aggrid).elements))


def _has_grid(user: User) -> bool:
    try:
        return bool(user.find(kind=ui.aggrid).elements)
    except AssertionError:
        return False


def _ref_rows(user: User) -> list[dict]:
    """Lignes affichées par la grille Familles / espèces / variétés."""
    return _grid(user).options["rowData"]


def _ref_labels(user: User) -> set[str]:
    """Familles, espèces et variétés présentes dans la grille."""
    return {v for r in _ref_rows(user) for v in (r["family"], r["crop"], r["variety"]) if v}


def _click_ref_row(user: User, **match) -> None:
    """Clic sur une ligne de la grille (événement « cellClicked » d'AG Grid), ex. crop="Tomate", variety="Zz"."""
    from nicegui import events
    grid = _grid(user)
    row = next(r for r in grid.options["rowData"] if all(r[k] == v for k, v in match.items()))
    for listener in grid._event_listeners.values():
        if listener.type == "cellClicked":
            events.handle_event(listener.handler, events.GenericEventArguments(
                sender=grid, client=grid.client, args={"data": row}))
            return
    raise AssertionError("aucun gestionnaire cellClicked sur la grille")


async def _open_plant_tab(user: User) -> None:
    await user.open("/parametres")
    user.find("Familles, espèces, variétés").click()
    await until(lambda: _has_grid(user))


def _select_crop(user: User, crop: str) -> None:
    _click_ref_row(user, crop=crop)


def _hp(user: User, marker: str):
    return next(iter(user.find(marker=marker).elements))


def _has(user: User, marker: str) -> bool:
    """user.find échoue quand rien n'est trouvé : ici on veut juste savoir si l'élément existe."""
    try:
        return bool(user.find(marker=marker).elements)
    except AssertionError:
        return False


async def test_only_used_filter_hides_unused_species_and_varieties(user: User, db):
    from monbeaujardin.core import appstate
    store = appstate.STORE
    crops = store.ref_options("crop")
    used_crops = {crops[i] for i in store.used_refs()["crop"]}
    family_id = next(f for f, n in store.ref_options("family").items() if n == "Brassicacées")
    brassica = {r["crop"] for r in store.ref_list("crop", family_id)}
    assert "Brocoli" in brassica - used_crops and brassica & used_crops      # le cas de test existe bien
    await _open_plant_tab(user)
    assert brassica <= _ref_labels(user)                                     # sans filtre : toutes les espèces
    _hp(user, "refs-only-used").set_value(True)
    await until(lambda: not (brassica - used_crops) & _ref_labels(user))
    assert brassica & used_crops <= _ref_labels(user)                        # seules les espèces utilisées restent
    _hp(user, "refs-only-used").set_value(False)
    await until(lambda: brassica <= _ref_labels(user))                       # filtre retiré : tout revient


async def test_only_used_filter_also_applies_to_varieties(user: User, db):
    from monbeaujardin.core import appstate
    store = appstate.STORE
    crop_id = next(i for i, n in store.ref_options("crop").items() if n == "Tomate")
    used = store.used_refs()["variety"]
    every = {r["variety"] for r in store.ref_list("variety", crop_id)}
    kept = {r["variety"] for r in store.ref_list("variety", crop_id) if r["variety_id"] in used}
    assert kept and kept < every                                             # Tomate a des variétés jamais plantées
    await _open_plant_tab(user)

    def tomato_varieties() -> set[str]:
        return {r["variety"] for r in _ref_rows(user) if r["crop"] == "Tomate" and r["variety"]}
    assert tomato_varieties() == every
    _hp(user, "refs-only-used").set_value(True)
    await until(lambda: tomato_varieties() == kept)


async def test_only_used_filter_choice_is_remembered(user: User, db):
    await _open_plant_tab(user)
    _hp(user, "refs-only-used").set_value(True)
    await user.open("/parametres")
    user.find("Familles, espèces, variétés").click()
    await until(lambda: _hp(user, "refs-only-used").value is True)


async def test_species_card_shows_theoretical_calendar_and_existing_series(user: User, db):
    from monbeaujardin.core import appstate
    from monbeaujardin.logic import plants_reference
    await _open_plant_tab(user)
    await user.should_see("Clique sur une ligne du tableau pour modifier ses données.")
    _select_crop(user, "Tomate")
    await user.should_see("Calendrier de référence — Tomate")
    lines = plants_reference.editable_rows("Tomate")
    assert lines and _hp(user, "plants-reference-0-step_start").value == lines[0]["step_start"]
    assert _hp(user, f"plants-reference-{len(lines) - 1}-harvest_end").value == lines[-1]["harvest_end"]
    assert not _has(user, f"plants-reference-{len(lines)}-step_start")                    # pas de ligne en trop
    # consultation : les séries existantes de l'espèce, dates en JJ-MM-AAAA
    tomate = next(i for i, n in appstate.STORE.ref_options("crop").items() if n == "Tomate")
    table = _hp(user, "plants-reference-series")
    assert len(table.rows) == len(appstate.STORE.list_crop_series(tomate)) == 3
    assert all(DATE_FR.fullmatch(r["planting"]) and DATE_FR.fullmatch(r["sowing"]) for r in table.rows)
    assert all(DATE_FR.fullmatch(r["harvest_start"]) for r in table.rows)


async def test_editing_the_theoretical_calendar_saves_to_the_json_file(user: User, db):
    import json
    from monbeaujardin.logic import plants_reference
    await _open_plant_tab(user)
    _select_crop(user, "Tomate")
    await user.should_see("Calendrier de référence — Tomate")
    before = json.loads(plants_reference.PATH.read_text("utf-8"))["cultures"]
    _hp(user, "plants-reference-0-step_start").set_value("5-3")
    _hp(user, "plants-reference-0-step_end_next").set_value(True)
    _hp(user, "plants-reference-0-variante").set_value("cerise")
    await user.should_see("modifications non enregistrées")
    assert json.loads(plants_reference.PATH.read_text("utf-8"))["cultures"] == before     # rien d'écrit avant « Enregistrer »
    user.find(marker="plants-reference-save").click()
    await user.should_see("enregistré")
    after = json.loads(plants_reference.PATH.read_text("utf-8"))["cultures"]
    first = after["Tomate"][0]
    assert first["fenetre_etape"]["debut"] == {"jour_mois": "05-03", "decalage_annee": 0}
    assert first["fenetre_etape"]["fin"]["decalage_annee"] == 1
    assert first["variante"] == "cerise" and "risque_gel" not in first and "code_secondaire" not in first
    assert {k: v for k, v in after.items() if k != "Tomate"} == {k: v for k, v in before.items() if k != "Tomate"}
    await until(lambda: not [e for e in user.find(kind=ui.label).elements if "non enregistrées" in e.text])


async def test_invalid_calendar_entry_is_refused_and_nothing_is_written(user: User, db):
    from monbeaujardin.logic import plants_reference
    await _open_plant_tab(user)
    _select_crop(user, "Tomate")
    await user.should_see("Calendrier de référence — Tomate")
    before = plants_reference.PATH.read_text("utf-8")
    _hp(user, "plants-reference-0-step_end").set_value("31-02")
    user.find(marker="plants-reference-save").click()
    await user.should_see("Ligne 1")
    await user.should_see("31-02")
    assert plants_reference.PATH.read_text("utf-8") == before


async def test_add_and_delete_calendar_lines_then_cancel_discards_edits(user: User, db):
    import json
    from monbeaujardin.logic import plants_reference
    await _open_plant_tab(user)
    _select_crop(user, "Tomate")
    await user.should_see("Calendrier de référence — Tomate")
    count = len(plants_reference.editable_rows("Tomate"))
    user.find(marker="plants-reference-add").click()
    await until(lambda: _has(user, f"plants-reference-{count}-step_start"))
    _hp(user, f"plants-reference-{count}-step_start").set_value("01-04")
    _hp(user, f"plants-reference-{count}-step_end").set_value("30-04")
    user.find(marker="plants-reference-cancel").click()               # annuler : la ligne ajoutée disparaît
    await until(lambda: not _has(user, f"plants-reference-{count}-step_start"))
    user.find(marker="plants-reference-add").click()
    await until(lambda: _has(user, f"plants-reference-{count}-step_start"))
    _hp(user, f"plants-reference-{count}-step_start").set_value("01-04")
    _hp(user, f"plants-reference-{count}-step_end").set_value("30-04")
    user.find(marker="plants-reference-save").click()
    await until(lambda: len(json.loads(plants_reference.PATH.read_text("utf-8"))["cultures"]["Tomate"]) == count + 1)
    saved = json.loads(plants_reference.PATH.read_text("utf-8"))["cultures"]["Tomate"]
    assert saved[-1]["id"] == max(l["id"] for l in saved[:-1]) + 1
    user.find(marker=f"plants-reference-{count}-delete").click()
    await until(lambda: not _has(user, f"plants-reference-{count}-step_start"))
    user.find(marker="plants-reference-save").click()
    await until(lambda: len(json.loads(plants_reference.PATH.read_text("utf-8"))["cultures"]["Tomate"]) == count)


async def test_species_without_calendar_can_get_one_and_series_list_can_be_empty(user: User, db):
    import json
    from monbeaujardin.logic import plants_reference
    plants_reference.save_crop("Brocoli", [])                         # espèce sans calendrier de référence
    await _open_plant_tab(user)
    _select_crop(user, "Brocoli")
    await user.should_see("Pas de calendrier de référence pour cette espèce")
    await user.should_see("Aucune série pour cette espèce.")
    user.find(marker="plants-reference-add").click()
    await until(lambda: _has(user, "plants-reference-0-step_start"))
    _hp(user, "plants-reference-0-step_start").set_value("01-03")
    _hp(user, "plants-reference-0-step_end").set_value("31-03")
    user.find(marker="plants-reference-save").click()
    await until(lambda: "Brocoli" in json.loads(plants_reference.PATH.read_text("utf-8"))["cultures"])
    assert json.loads(plants_reference.PATH.read_text("utf-8"))["cultures"]["Brocoli"][0]["id"] == 1


async def test_selecting_another_row_replaces_the_species_card(user: User, db):
    await _open_plant_tab(user)
    _select_crop(user, "Tomate")
    await user.should_see("Calendrier de référence — Tomate")
    _select_crop(user, "Aubergine")                            # autre ligne : la carte suit l'espèce choisie
    await user.should_see("Calendrier de référence — Aubergine")
    await user.should_not_see("Calendrier de référence — Tomate")


# ---------------------------------------------------------------- changer la longueur d'une série placée
async def _open_placed_series(user: User, db) -> int:
    await user.open("/plan")
    user.find(marker="plan-tab-tableur").click()                 # le tableau cliquable est dans l'onglet Tableur
    await until(lambda: user.find(marker="plan-sheet").elements)
    placed = {r[0] for r in q(db, "SELECT planting_id FROM planting_location")}
    table = next(iter(user.find(marker="plan-sheet").elements))
    pid = next(r["planting_id"] for r in table.rows if r["planting_id"] in placed)
    user.find(marker="plan-sheet").trigger("rowclick", args=pid)
    await user.should_see("Enregistrer")
    return pid


async def test_changing_series_length_updates_its_bed_and_the_garden_view(user: User, db):
    from monbeaujardin.core import appstate
    from monbeaujardin.logic import plan_logic
    from monbeaujardin.views import views_vue
    pid = await _open_placed_series(user, db)
    rows, spacing, start = q(db, "SELECT rows, spacing_plants, substr(planting_date,1,10) FROM planting_view "
                                 "WHERE planting_id=?", pid)[0]
    num(user, "Longueur (m)").set_value(7)
    user.find(content="Enregistrer").click()
    await until(lambda: q(db, "SELECT length FROM planting WHERE planting_id=?", pid) == [(7.0,)])
    # avant : la planche gardait l'ancienne longueur et la Vue n'était pas à jour
    assert q(db, "SELECT length FROM planting_location WHERE planting_id=?", pid) == [(7.0,)]
    item = next(i for items in views_vue.plantings_on(appstate.STORE, start).values() for i in items
                if i["planting_id"] == pid)
    assert item["dots"] == plan_logic.plants_for(7, rows, spacing)


async def test_changing_length_of_a_series_split_on_two_beds_keeps_the_split(user: User, db):
    pid = await _open_placed_series(user, db)
    length = q(db, "SELECT length FROM planting WHERE planting_id=?", pid)[0][0]
    first = q(db, "SELECT location_id FROM planting_location WHERE planting_id=?", pid)[0][0]
    other = q(db, "SELECT location_id FROM planting_location WHERE planting_id<>? AND location_id<>? LIMIT 1",
              pid, first)[0][0]
    con = sqlite3.connect(db)                       # répartition sur deux planches : 1 m sur la 2e, le reste sur la 1re
    con.execute("UPDATE planting_location SET length=? WHERE planting_id=?", (length - 1, pid))
    con.execute("INSERT INTO planting_location(planting_id,location_id,length) VALUES(?,?,1)", (pid, other))
    con.commit(); con.close()
    from monbeaujardin.core import appstate
    shown = [(r["location_id"], r["length"]) for r in appstate.STORE.get_planting(pid)["emplacements"]]
    assert len(shown) == 2 and sum(n for _, n in shown) == length
    await user.open("/plan")
    user.find(marker="plan-tab-tableur").click()
    await until(lambda: user.find(marker="plan-sheet").elements)
    user.find(marker="plan-sheet").trigger("rowclick", args=pid)
    await user.should_see("Enregistrer")
    num(user, "Longueur (m)").set_value(length + 2)
    user.find(content="Enregistrer").click()
    await until(lambda: q(db, "SELECT length FROM planting WHERE planting_id=?", pid) == [(length + 2,)])
    beds = dict(q(db, "SELECT location_id, length FROM planting_location WHERE planting_id=?", pid))
    expected = dict(shown)
    expected[shown[-1][0]] += 2                       # la dernière planche (ordre d'affichage) absorbe l'écart
    assert beds == expected and sum(beds.values()) == length + 2


# ---------------------------------------------------------------- calendrier de référence : durées, semaines, graphique
async def test_reference_calendar_shows_duration_weeks_and_a_bar_graph_that_follows_the_edits(user: User, db):
    from monbeaujardin.logic import plants_reference
    await _open_plant_tab(user)
    _select_crop(user, "Tomate")
    await user.should_see("Calendrier de référence — Tomate")
    first = plants_reference.editable_rows("Tomate")[0]
    expected = "Période " + plants_reference.window_summary(first["step_start"], first["step_start_next"], first["step_end"],
                                                     first["step_end_next"])
    assert _hp(user, "plants-reference-0-step-summary").text == expected                  # durée + semaines + dates
    assert "jours" in expected and "(S" in expected
    bar = _hp(user, "plants-reference-0-bar")
    assert bar.content.startswith("<svg") and plants_reference.GREY in bar.content       # barres grises sur les mois
    before = bar.content
    _hp(user, "plants-reference-0-step_start").set_value("01-03")
    _hp(user, "plants-reference-0-step_end").set_value("31-03")
    _hp(user, "plants-reference-0-step_start_next").set_value(False)
    _hp(user, "plants-reference-0-step_end_next").set_value(False)
    live = "Période " + plants_reference.window_summary("01-03", False, "31-03", False)
    await until(lambda: _hp(user, "plants-reference-0-step-summary").text == live)
    assert live.endswith("· 31 jours") and _hp(user, "plants-reference-0-bar").content != before
    _hp(user, "plants-reference-0-step_end").set_value("15-02")                            # fin avant le début, sans « année suivante »
    await until(lambda: "incomplète ou invalide" in _hp(user, "plants-reference-0-step-summary").text)
    _hp(user, "plants-reference-0-step_end_next").set_value(True)                          # …avec « année suivante » : 352 jours
    await until(lambda: _hp(user, "plants-reference-0-step-summary").text.endswith("· 352 jours"))
    _hp(user, "plants-reference-0-harvest_start").set_value("")
    _hp(user, "plants-reference-0-harvest_end").set_value("")
    await until(lambda: _hp(user, "plants-reference-0-harvest-summary").text == "Pas de récolte pour cette ligne")


async def test_the_starred_checkbox_is_now_called_late_harvest_possible(user: User, db):
    await _open_plant_tab(user)
    _select_crop(user, "Aubergine")
    await user.should_see("Calendrier de référence — Aubergine")
    await user.should_see("Récolte tardive possible")
    await user.should_not_see("Récolte marquée")


async def test_no_screen_names_the_original_calendar_product(user: User, db):
    await _open_plant_tab(user)
    _select_crop(user, "Tomate")
    await user.should_see("Calendrier de référence — Tomate")
    texts = " ".join(str(e.text) for e in user.find(kind=ui.label).elements)
    assert "plants_de_reference.json" not in texts and "théorique" not in texts


async def test_series_form_help_window_shows_the_reference_calendar_with_durations_and_graph(user: User, db):
    await open_new_series(user)
    crop = pick(user, ui.select, label="Espèce")
    crop.set_value(next(k for k, v in crop.options.items() if v == "Aubergine") if isinstance(crop.options, dict)
                   else "Aubergine")
    user.find(marker="series-calendar-help").click()
    await user.should_see("Calendrier de référence — Aubergine")
    table = next(t for t in user.find(kind=ui.table).elements if any(c["name"] == "bar" for c in t.columns))
    assert "Calendrier" in [c["label"] for c in table.columns]
    assert all("<svg" in r["bar"] and re.search(r"S\d+ → S\d+ · \d+ j", r["window"]) for r in table.rows)
    assert any(r["note"] == "récolte tardive possible" for r in table.rows)
    texts = " ".join(str(e.text) for e in user.find(kind=ui.label).elements)
    assert "plants_de_reference.json" not in texts


async def test_series_help_window_shows_the_saved_market_reference_prices(user: User, db, monkeypatch):
    from monbeaujardin.logic import marche, rnm
    import rnm_fixtures as fx
    monkeypatch.setattr(rnm, "fetch_html", fx.fake_fetch({"carotte": fx.CARROT}))
    marche.fetch_entry("Carotte", "carotte")                         # recherche faite dans Paramètres

    def boom(*a, **k):
        raise AssertionError("accès réseau interdit")
    monkeypatch.setattr(rnm, "fetch_html", boom)
    await open_new_series(user)
    crop = pick(user, ui.select, label="Espèce")
    crop.set_value(next(k for k, v in crop.options.items() if v == "Carotte"))
    user.find(marker="series-calendar-help").click()
    await user.should_see("Prix de référence")
    table = next(t for t in user.find(kind=ui.table).elements if any(c["name"] == "minmax" for c in t.columns))
    assert [(r["stade"], r["prix"], r["minmax"], r["n"], r["date"]) for r in table.rows] == [
        ("Grossistes", "2,6", "2,4 – 2,9", 1, "08-10-2026"), ("Expédition", "2,7", "2,1 – 3,2", 2, "08-10-2026")]
    await user.should_see("relevé du 08-10-2026")
    await user.should_not_see("Aucun prix de référence enregistré")


async def test_series_help_window_hides_prices_section_without_reference_prices(user: User, db):
    """Sans prix de référence, la section n'apparaît pas du tout (aucun message)."""
    await open_new_series(user)
    crop = pick(user, ui.select, label="Espèce")
    crop.set_value(next(k for k, v in crop.options.items() if v == "Carotte"))
    user.find(marker="series-calendar-help").click()
    await user.should_see("Calendrier de référence — Carotte")
    await user.should_not_see("Prix de référence")
    await user.should_not_see("Aucun prix de référence enregistré")


# ---------------------------------------------------------------- calendrier de référence : « Utiliser » et graphique de la série
async def test_reference_calendar_no_longer_has_frost_risk_or_secondary_code(user: User, db):
    await _open_plant_tab(user)
    _select_crop(user, "Tomate")
    await user.should_see("Calendrier de référence — Tomate")
    await user.should_see("Récolte tardive possible")
    await user.should_not_see("Risque de gel")
    await user.should_not_see("Code secondaire")
    assert not _has(user, "plants-reference-0-risque_gel") and not _has(user, "plants-reference-0-code_secondaire")


async def _series_form_for(user: User, crop: str) -> None:
    await open_new_series(user)
    select = pick(user, ui.select, label="Espèce")
    select.set_value(next(k for k, v in select.options.items() if v == crop) if isinstance(select.options, dict)
                     else crop)


def _field(user: User, kind, label: str):
    return pick(user, kind, label=label)


async def test_series_form_draws_the_entered_dates_on_month_columns(user: User, db):
    await _series_form_for(user, "Aubergine")
    type_select_el(user).set_value(1)                                                   # départ connu : semis direct
    await until(lambda: "<svg" in _hp(user, "series-calendar-bar").content
                and ">Pépinière<" not in _hp(user, "series-calendar-bar").content)
    svg = _hp(user, "series-calendar-bar").content
    assert ">Culture<" in svg and ">Récolte<" in svg and ">Pépinière<" not in svg      # type 1 : pas de pépinière
    assert re.findall(r">([A-Z])</text>", svg)[:12] == list("JFMAMJJASOND")
    type_select_el(user).set_value(2)                                                   # mes plants : la pépinière apparaît
    await until(lambda: ">Pépinière<" in _hp(user, "series-calendar-bar").content)
    before = _hp(user, "series-calendar-bar").content
    _field(user, ui.number, "Jours jusqu'à récolte").set_value(120)                    # le graphique suit la saisie
    await until(lambda: _hp(user, "series-calendar-bar").content != before)


async def test_help_window_offers_use_and_applies_the_line_to_the_series(user: User, db):
    from datetime import date
    from monbeaujardin.logic import plants_reference
    crop = "Aubergine"
    groups = plants_reference.decode(crop)
    index, item = next((i, l) for i, l in enumerate(groups[0]["lines"])
                       if l["row"]["etape"] in ("plantation", "mise_en_place_des_plants") and l["row"]["harvest_start"])
    await _series_form_for(user, crop)
    user.find(marker="series-calendar-help").click()
    await user.should_see("Calendrier de référence — Aubergine")
    table = _hp(user, "calendar-table-0")
    assert [c["name"] for c in table.columns][-1] == "use"                              # colonne du bouton « Utiliser »
    assert "frost" not in [c["name"] for c in table.columns] and "Risque de gel" not in [c["label"] for c in table.columns]
    user.find(marker="calendar-table-0").trigger("use", args=str(index))
    row = item["row"]
    await until(lambda: _field(user, ui.input, "Date de plantation").iso[5:] == _expected_md(row))
    planting = date.fromisoformat(_field(user, ui.input, "Date de plantation").iso)
    assert planting >= date.today()                                                       # prochaine occurrence
    expected = plants_reference.plan_from_line(row, current_type=int(type_select_el(user).value), dtt=0, year=planting.year)
    assert planting.isoformat() == expected["planting_date"] or row["etape"] == "mise_en_place_des_plants"
    await until(lambda: _field(user, ui.number, "Jours jusqu'à récolte").value == expected["dtm"])
    assert _field(user, ui.number, "Fenêtre récolte (j)").value == expected["harvest_window"]
    # le début et la fin de récolte calculés par le formulaire sont ceux de la ligne
    assert _field(user, ui.input, "Début récolte").value.startswith(date.fromisoformat(expected["harvest_start"]).strftime("%d-%m-%Y"))
    assert _field(user, ui.input, "Fin récolte").value.startswith(date.fromisoformat(expected["harvest_end"]).strftime("%d-%m-%Y"))
    await user.should_see("Calendrier de référence appliqué")


def _expected_md(row: dict) -> str:
    day, month = row["step_start"].split("-")
    return f"{month}-{day}"


async def test_using_a_sowing_line_switches_the_series_to_mes_plants(user: User, db):
    from monbeaujardin.logic import plants_reference
    crop = "Tomate"
    index = next(i for i, l in enumerate(plants_reference.decode(crop)[0]["lines"]) if l["row"]["etape"] == "semis_sous_abri")
    await _series_form_for(user, crop)
    type_select_el(user).set_value(1)                                                   # départ connu : semis direct
    await until(lambda: ">Pépinière<" not in _hp(user, "series-calendar-bar").content)
    user.find(marker="series-calendar-help").click()
    await user.should_see("Calendrier de référence — Tomate")
    user.find(marker="calendar-table-0").trigger("use", args=str(index))
    await until(lambda: type_select_el(user).value == 2)
    await until(lambda: ">Pépinière<" in _hp(user, "series-calendar-bar").content)


async def test_using_a_line_when_editing_keeps_the_year_of_the_series(user: User, db):
    from monbeaujardin.logic import plants_reference
    pid = await _open_placed_series(user, db)
    year = q(db, "SELECT substr(planting_date,1,4) FROM planting_view WHERE planting_id=?", pid)[0][0]
    crop = q(db, "SELECT crop FROM planting_view WHERE planting_id=?", pid)[0][0]
    groups = plants_reference.decode(crop)
    assert groups, crop
    user.find(marker="series-calendar-help").click()
    await user.should_see(f"Calendrier de référence — {crop}")
    user.find(marker="calendar-table-0").trigger("use", args="0")
    await until(lambda: _field(user, ui.input, "Date de plantation").iso[:4] == year)       # l'année de la série est conservée


async def test_variety_merge_button_merges_without_error(user: User, db, caplog):
    from monbeaujardin.core import appstate

    crop_id = next(i for i, n in appstate.STORE.ref_options("crop").items() if n == "Tomate")
    source = appstate.STORE.ref_save("variety", {"variety": "Zz source"}, parent_id=crop_id)
    target = appstate.STORE.ref_save("variety", {"variety": "Zz cible"}, parent_id=crop_id)
    await _open_plant_tab(user)
    _click_ref_row(user, crop="Tomate", variety="Zz source")
    user.find(marker="ref-merge-variety").click()
    pick(user, ui.select, label="Variété à conserver").set_value(target)
    user.find(kind=ui.button, content="Fusionner").click()
    await user.should_see("Fusion faite")
    assert source not in [r["variety_id"] for r in appstate.STORE.ref_list("variety", crop_id)]
    assert "has been deleted" not in caplog.text
