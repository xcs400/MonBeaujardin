"""Paramètres → Sauvegardes : sauvegarde complète et restauration."""
import asyncio
import io
import json

from nicegui import ui
from nicegui.elements.upload_files import SmallFileUpload
from nicegui.testing import User
from PIL import Image

from monbeaujardin.core import appstate, archive
from monbeaujardin.core import store as store_module
from monbeaujardin.logic import plants_reference, variety_images


async def until(cond, timeout: float = 4.0):
    last = None
    for _ in range(int(timeout / 0.05)):
        try:
            if cond():
                return
        except Exception as exc:          # élément pas encore affiché
            last = exc
        await asyncio.sleep(0.05)
    raise AssertionError(f"l'interface ne s'est pas mise à jour à temps ({last})")


def mark(user: User, marker: str):
    return next(iter(user.find(marker=marker).elements))


def seed() -> None:
    """Un jardin avec une illustration et des correspondances (sinon ces catégories n'existent pas dans le zip)."""
    from monbeaujardin.logic import marche
    variety_images.IMAGE_DIR.joinpath("tomate.png").write_bytes(png())
    variety_images.MAPPING_FILE.write_text(json.dumps({"Tomate|Rio": {"image": "tomate.png"}}), "utf-8")
    marche.MAP_FILE.write_text(json.dumps({"Tomate": "14"}), "utf-8")


async def open_backups(user: User) -> None:
    await user.open("/parametres")
    user.find(kind=ui.tab, content="Sauvegardes").click()
    await user.should_see("Sauvegarde complète")


def full_zips():
    folder = store_module.BACKUP_DIR
    return sorted(folder.glob(f"{archive.FULL_PREFIX}*.zip")) if folder.exists() else []


def png() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (6, 6), (20, 120, 220)).save(buffer, "PNG")
    return buffer.getvalue()


async def send(user: User, data: bytes, name: str = "sauvegarde.zip") -> None:
    await mark(user, "restore-upload").handle_uploads(
        [SmallFileUpload(name=name, content_type="application/zip", _data=data)])


async def test_create_button_builds_a_valid_full_backup_and_lists_it(user: User, db):
    seed()
    await open_backups(user)
    await user.should_see("Aucune sauvegarde complète pour l'instant.")
    user.find(marker="backup-full-create").click()
    await until(lambda: len(full_zips()) == 1)
    inspection = archive.inspect_archive(full_zips()[0])
    assert inspection.ok and set(inspection.categories) == set(archive.CATEGORIES)
    assert inspection.categories["illustrations"]["count"] == 1
    await until(lambda: any(r["nom"] == full_zips()[0].name for r in mark(user, "backup-full-table").rows))


async def test_the_database_can_be_left_out(user: User, db):
    await open_backups(user)
    mark(user, "backup-full-include-db").set_value(False)
    user.find(marker="backup-full-create").click()
    await until(lambda: len(full_zips()) == 1)
    assert "database" not in archive.inspect_archive(full_zips()[0]).categories


async def test_restore_dialog_offers_the_categories_and_restores_only_the_chosen_ones(user: User, db, tmp_path):
    seed()
    original = plants_reference.PATH.read_text("utf-8")
    zip_path = tmp_path / "sauv.zip"
    archive.build_archive(zip_path, db_path=db)
    plants_reference.save_crop("Ail", [])                                          # perte
    variety_images.IMAGE_DIR.joinpath("tomate.png").unlink()
    await open_backups(user)
    await send(user, zip_path.read_bytes())
    await user.should_see("Que veux-tu restaurer ?")
    assert mark(user, "restore-cat-reference_calendar").value is True
    assert mark(user, "restore-cat-illustrations").value is True
    assert mark(user, "restore-cat-database").value is False                # la base : uniquement si on le demande
    mark(user, "restore-cat-illustrations").set_value(False)                # on ne restaure que le calendrier
    user.find(marker="restore-confirm").click()
    await until(lambda: plants_reference.PATH.read_text("utf-8") == original)
    assert not variety_images.IMAGE_DIR.joinpath("tomate.png").exists()
    assert list(store_module.BACKUP_DIR.glob(f"{archive.SAFETY_PREFIX}*.zip"))     # sauvegarde de sécurité faite
    assert not list(store_module.BACKUP_DIR.glob(".upload-*"))                     # zip téléversé nettoyé


async def test_restoring_the_database_makes_the_restored_copy_the_active_one(user: User, db, tmp_path):
    seed()
    zip_path = tmp_path / "sauv.zip"
    archive.build_archive(zip_path, db_path=db)
    before = appstate.STORE.path
    await open_backups(user)
    await send(user, zip_path.read_bytes())
    await user.should_see("Que veux-tu restaurer ?")
    for key in ("reference_calendar", "mappings", "illustrations", "settings"):
        mark(user, f"restore-cat-{key}").set_value(False)
    mark(user, "restore-cat-database").set_value(True)
    user.find(marker="restore-confirm").click()
    await until(lambda: "restauree" in appstate.STORE.path.name)
    assert appstate.STORE.path.parent == store_module.DATABASE_IMPORT_DIR and before.exists()
    assert store_module.Store.check_file(appstate.STORE.path) == ""


async def test_a_corrupt_upload_is_refused_without_any_dialog_or_change(user: User, db):
    before = plants_reference.PATH.read_text("utf-8")
    await open_backups(user)
    await send(user, b"ceci n'est pas une sauvegarde")
    await user.should_see("n'est pas une archive zip")
    await user.should_not_see("Que veux-tu restaurer ?")
    assert plants_reference.PATH.read_text("utf-8") == before
    assert not list(store_module.BACKUP_DIR.glob(".upload-*"))
    assert not list(store_module.BACKUP_DIR.glob(f"{archive.SAFETY_PREFIX}*"))


async def test_a_backup_kept_on_the_server_can_be_restored_from_the_list(user: User, db):
    summary = archive.create_full_backup(db)
    plants_reference.save_crop("Ail", [])
    await open_backups(user)
    table = mark(user, "backup-full-table")
    assert [r["nom"] for r in table.rows] == [summary["path"].name]
    user.find(marker="backup-full-table").trigger("restore", args=summary["path"].name)
    await user.should_see("Que veux-tu restaurer ?")
    user.find(marker="restore-confirm").click()
    await until(lambda: plants_reference.editable_rows("Ail"))
    assert summary["path"].exists()                                                # la sauvegarde conservée n'est pas supprimée


async def test_read_only_lock_disables_the_restoration(user: User, db):
    appstate.set_option(read_only=True)
    await open_backups(user)
    assert mark(user, "restore-upload").enabled is False
    await user.should_see("la restauration est désactivée")
