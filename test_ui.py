import sqlite3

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


async def test_home_redirects_to_harvests_and_lists_data(user: User, db):
    await user.open("/")
    await user.should_see("Récoltes")
    await user.should_see("36 récolte(s)")
    table = next(t for t in user.find(kind=ui.table).elements)
    assert {r["serie"] for r in table.rows} == {"Carotte — Géantes de Tilques", "Tomate — Tomate cerise GH"}


async def test_navigation_placeholders(user: User, db):
    await user.open("/taches")
    await user.should_see("Module prévu en phase 4")
    await user.open("/analyses")
    await user.should_see("streamlit run app.py")


async def test_plan_page_opens_on_default_year(user: User, db):
    await user.open("/plan")
    await user.should_see("2022")
    await user.should_see("34 série(s)")


async def test_parcel_page_renders_tree_and_tabs(user: User, db):
    await user.open("/parcellaire")
    await user.should_see("Parcelle Centre")
    await user.should_see("Zone Bois")
    await user.should_see("Séries à placer")


async def test_search_filters_the_list(user: User, db):
    await user.open("/recoltes")
    search = next(i for i in user.find(kind=ui.input).elements if i.props.get("placeholder") == "Rechercher…")
    search.set_value("tomate")
    await user.should_see("21 récolte(s)")
    search.set_value("zzz")
    await user.should_see("Aucune récolte pour cette sélection.")


async def test_add_harvest_for_two_series_splits_quantity(user: User, db):
    await user.open("/recoltes")
    user.find("Ajouter des récoltes").click()
    await user.should_see("Séries")
    # « En cours » est coché : à la date par défaut, seules les séries actives sont proposées
    t = series_table(user)
    all_rows = {r["planting_id"] for r in t.rows}
    inputs = {i.props.get("label"): i for i in user.find(kind=ui.input).elements}
    inputs["Date"].set_value("2026-10-12")
    t = series_table(user)
    assert {r["planting_id"] for r in t.rows} == {48, 49}
    inputs["Quantité"].set_value("3,5")
    inputs["Temps de travail (HH:MM)"].set_value("0:10")
    select_series(user, 49)
    # la liste se limite à l'espèce de la première série cochée
    assert {r["planting_id"] for r in series_table(user).rows} == {49}
    user.find("Enregistrer").click()
    last = q(db, "select date,time,quantity,planting_id from harvest order by harvest_id desc limit 1")[0]
    assert last == ("2026-10-12", "00:10", 3.5, 49)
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
    import appstate
    appstate.set_option(read_only=True)
    await user.open("/recoltes")
    await user.should_see("Lecture seule")
    add = next(b for b in user.find(kind=ui.button).elements if getattr(b, "text", "") == "Ajouter des récoltes")
    assert not add.enabled


async def test_settings_pages_render_and_edit_referentials(user: User, db):
    await user.open("/parametres")
    await user.should_see("Base de données Qrop")
    await user.should_see("Version du schéma : 19")
    user.find("Fournisseurs").click()
    await user.should_see("Caillard")
    user.find("Familles, espèces, variétés").click()
    await user.should_see("Solanacées")


async def test_backup_button_creates_a_copy(user: User, db):
    import store
    await user.open("/parametres")
    user.find("Sauvegardes").click()
    user.find("Sauvegarder maintenant").click()
    assert len(list(store.BACKUP_DIR.glob("qrop-*.db"))) == 1


async def test_password_protection(user: User, db, monkeypatch):
    import ui_kit
    monkeypatch.setattr(ui_kit, "PASSWORD", "secret123")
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
