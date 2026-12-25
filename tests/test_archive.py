"""Sauvegarde complète : base + calendrier de référence + correspondances + illustrations + réglages."""
import hashlib
import io
import json
import sqlite3
import zipfile
from pathlib import Path

import pytest
from PIL import Image

from monbeaujardin.core import archive, config
from monbeaujardin.core import store as store_module
from monbeaujardin.logic import plants_reference, marche, variety_images


def png(color=(200, 30, 30)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), color).save(buffer, "PNG")
    return buffer.getvalue()


@pytest.fixture
def world(db, tmp_path):
    """Un jardin avec des illustrations, des correspondances et des réglages propres."""
    variety_images.IMAGE_DIR.joinpath("tomate.png").write_bytes(png())
    variety_images.IMAGE_DIR.joinpath("Courge butternut.webp").write_bytes(png((10, 200, 10)))
    variety_images.MAPPING_FILE.write_text(json.dumps({"Tomate|Rio": {"image": "tomate.png"}}), "utf-8")
    marche.MAP_FILE.write_text(json.dumps({"Tomate": "14"}), "utf-8")
    config.update(date_display="full", show_supplier=True, password_hash="SECRET-HASH", secret="SESSION-SECRET")
    return tmp_path


def make(tmp_path, name="sauv.zip", db=None, include_database=True) -> Path:
    archive.build_archive(tmp_path / name, db_path=db, include_database=include_database)
    return tmp_path / name


def rewrite(source: Path, dest: Path, change) -> Path:
    """Copie un zip en laissant ``change(name, data)`` modifier chaque fichier (None = le retirer)."""
    with zipfile.ZipFile(source) as src, zipfile.ZipFile(dest, "w") as out:
        for info in src.infolist():
            data = change(info.filename, src.read(info.filename))
            if data is not None:
                out.writestr(info.filename, data)
    return dest


# ---------------------------------------------------------------- création
def test_archive_contains_the_database_and_everything_outside_it(world, db):
    path = make(world, db=db)
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
    assert {"manifest.json", f"base_de_donnees/{db.name}", archive.CALENDAR_NAME, "correspondances/variety_images.json",
            "correspondances/rnm_mapping.json", "illustrations/tomate.png", "illustrations/Courge butternut.webp",
            "reglages/reglages.json"} <= names
    inspection = archive.inspect_archive(path)
    assert inspection.ok and set(inspection.categories) == set(archive.CATEGORIES)
    assert inspection.categories["illustrations"]["count"] == 2


def test_database_is_optional(world, db):
    inspection = archive.inspect_archive(make(world, db=db, include_database=False))
    assert inspection.ok and "database" not in inspection.categories
    assert "database" not in archive.inspect_archive(make(world, "b.zip", db=None)).categories


def test_settings_never_contain_secrets_or_the_database_path(world, db):
    with zipfile.ZipFile(make(world, db=db)) as z:
        raw = b"".join(z.read(n) for n in z.namelist() if not n.startswith(("base_de_donnees", "illustrations")))
        settings = json.loads(z.read("reglages/reglages.json"))
    assert settings == {"date_display": "full", "show_supplier": True}
    assert b"SECRET-HASH" not in raw and b"SESSION-SECRET" not in raw and str(db).encode() not in raw


def test_the_database_in_the_zip_is_a_consistent_valid_copy(world, db, tmp_path):
    with zipfile.ZipFile(make(world, db=db)) as z:
        (tmp_path / "copy.db").write_bytes(z.read(f"base_de_donnees/{db.name}"))
    assert store_module.Store.check_file(tmp_path / "copy.db") == ""
    count = lambda path: sqlite3.connect(path).execute("SELECT COUNT(*) FROM planting").fetchone()[0]
    assert count(tmp_path / "copy.db") == count(db)


# ---------------------------------------------------------------- vérification
def test_not_a_zip_or_not_ours_is_refused(world, tmp_path):
    (tmp_path / "x.zip").write_bytes(b"pas un zip")
    assert "zip" in archive.inspect_archive(tmp_path / "x.zip").error
    other = tmp_path / "autre.zip"
    with zipfile.ZipFile(other, "w") as z:
        z.writestr("a.txt", "bonjour")
    assert "manifest" in archive.inspect_archive(other).error


def test_altered_file_is_detected(world, db, tmp_path):
    good = make(world, db=db)
    bad = rewrite(good, tmp_path / "bad.zip",
                  lambda n, d: d.replace(b"Rio", b"RIO") if n == "correspondances/variety_images.json" else d)
    inspection = archive.inspect_archive(bad)
    assert not inspection.ok and "altéré" in inspection.error
    nobody = rewrite(good, tmp_path / "missing.zip", lambda n, d: None if n == "illustrations/tomate.png" else d)
    assert not archive.inspect_archive(nobody).ok


def test_forged_manifest_with_unsafe_names_is_refused(world, db, tmp_path):
    good = make(world, db=db)
    for evil in ("illustrations/../../etc/passwd", "../evil.json", "illustrations/sub/x.png", "/abs.json",
                 "illustrations/.hidden.png", "illustrations/script.sh", "base_de_donnees/../x.db"):
        def change(name, data, evil=evil):
            if name != "manifest.json":
                return data
            manifest = json.loads(data)
            manifest["files"].append({"path": evil, "category": "illustrations", "size": 0,
                                      "sha256": hashlib.sha256(b"").hexdigest()})
            return json.dumps(manifest)
        forged = rewrite(good, tmp_path / "forged.zip", change)
        with zipfile.ZipFile(forged, "a") as z:
            z.writestr(evil, b"")
        assert not archive.inspect_archive(forged).ok, evil


def test_unreadable_json_and_wrong_content_are_refused(world, db, tmp_path):
    def refresh(path, name, content):          # remplace un fichier ET met le manifeste à jour (zip « propre » mais absurde)
        def change(n, data):
            if n == name:
                return content
            if n == "manifest.json":
                manifest = json.loads(data)
                for item in manifest["files"]:
                    if item["path"] == name:
                        item.update(size=len(content), sha256=hashlib.sha256(content).hexdigest())
                return json.dumps(manifest)
            return data
        return rewrite(path, tmp_path / f"{len(content)}.zip", change)
    good = make(world, db=db)
    assert "JSON" in archive.inspect_archive(refresh(good, archive.CALENDAR_NAME, b"{pas du json")).error
    assert "inattendu" in archive.inspect_archive(refresh(good, archive.CALENDAR_NAME, b'{"autre": 1}')).error
    assert not archive.inspect_archive(refresh(good, "correspondances/rnm_mapping.json", b"[1, 2]")).ok


def test_newer_format_and_zip_bomb_limits(world, db, tmp_path, monkeypatch):
    good = make(world, db=db)
    newer = rewrite(good, tmp_path / "newer.zip", lambda n, d: json.dumps({**json.loads(d), "format": 99})
                    if n == "manifest.json" else d)
    assert "plus récente" in archive.inspect_archive(newer).error
    monkeypatch.setattr(archive, "MAX_UNCOMPRESSED", 1000)
    assert "volumineux" in archive.inspect_archive(good).error
    monkeypatch.setattr(archive, "MAX_UNCOMPRESSED", 10**9)
    monkeypatch.setattr(archive, "MAX_MEMBERS", 3)
    assert "plus de 3 fichiers" in archive.inspect_archive(good).error


# ---------------------------------------------------------------- restauration
def damage(world):
    """Simule une perte : calendrier modifié, correspondances effacées, une illustration perdue et une autre ajoutée."""
    plants_reference.save_crop("Ail", [])
    variety_images.MAPPING_FILE.write_text("{}", "utf-8")
    marche.MAP_FILE.unlink()
    (variety_images.IMAGE_DIR / "tomate.png").unlink()
    (variety_images.IMAGE_DIR / "Courge butternut.webp").write_bytes(png((1, 2, 3)))     # modifiée
    (variety_images.IMAGE_DIR / "nouvelle.png").write_bytes(png((9, 9, 9)))              # ajoutée après la sauvegarde
    config.update(date_display="week", show_supplier=False)


def test_restore_brings_back_everything_outside_the_database(world, db):
    original_calendar = plants_reference.PATH.read_text("utf-8")
    original_butternut = (variety_images.IMAGE_DIR / "Courge butternut.webp").read_bytes()
    path = make(world, db=db)
    damage(world)
    assert plants_reference.editable_rows("Ail") == []
    report = archive.restore_archive(path, ["reference_calendar", "mappings", "illustrations", "settings"],
                                     current_db=db)
    assert report.restored == {"reference_calendar": 1, "mappings": 2, "illustrations": 2, "settings": 1}
    assert plants_reference.PATH.read_text("utf-8") == original_calendar and plants_reference.editable_rows("Ail")   # cache relu aussi
    assert json.loads(variety_images.MAPPING_FILE.read_text("utf-8")) == {"Tomate|Rio": {"image": "tomate.png"}}
    assert json.loads(marche.MAP_FILE.read_text("utf-8")) == {"Tomate": "14"}
    assert (variety_images.IMAGE_DIR / "tomate.png").read_bytes() == png()
    assert (variety_images.IMAGE_DIR / "Courge butternut.webp").read_bytes() == original_butternut
    assert (variety_images.IMAGE_DIR / "nouvelle.png").exists()              # jamais supprimée
    assert report.settings == {"date_display": "full", "show_supplier": True} and report.database is None
    assert report.skipped == []


def test_restore_only_the_requested_categories(world, db):
    path = make(world, db=db)
    damage(world)
    archive.restore_archive(path, ["illustrations"], current_db=db)
    assert (variety_images.IMAGE_DIR / "tomate.png").exists()
    assert variety_images.MAPPING_FILE.read_text("utf-8") == "{}"             # correspondances non touchées
    assert plants_reference.editable_rows("Ail") == []                                # calendrier non touché
    assert not marche.MAP_FILE.exists()


def test_a_safety_backup_of_the_current_state_is_made_first(world, db):
    path = make(world, db=db)
    damage(world)
    report = archive.restore_archive(path, ["reference_calendar"], current_db=db)
    assert report.safety and report.safety.name.startswith(archive.SAFETY_PREFIX) and report.safety.exists()
    inspection = archive.inspect_archive(report.safety)
    assert inspection.ok and "database" in inspection.categories
    with zipfile.ZipFile(report.safety) as z:                                  # l'état AVANT restauration (Ail vide)
        calendar = json.loads(z.read(archive.CALENDAR_NAME))
    assert "Ail" not in calendar["cultures"]
    assert any(item["securite"] for item in archive.list_full_backups())


def test_restoring_the_database_puts_a_validated_copy_in_the_import_folder(world, db):
    path = make(world, db=db)
    before = db.read_bytes()
    report = archive.restore_archive(path, ["database"], current_db=db)
    assert report.database and report.database.parent == store_module.DATABASE_IMPORT_DIR
    assert "restauree" in report.database.name and store_module.Store.check_file(report.database) == ""
    assert db.read_bytes() == before                                           # la base actuelle n'est jamais touchée


def test_an_invalid_archive_restores_nothing_and_makes_no_safety_backup(world, db, tmp_path):
    path = make(world, db=db)
    bad = rewrite(path, tmp_path / "bad.zip", lambda n, d: d + b"x" if n == archive.CALENDAR_NAME else d)
    damage(world)
    before = plants_reference.PATH.read_text("utf-8")
    with pytest.raises(archive.ArchiveError, match="altéré"):
        archive.restore_archive(bad, ["reference_calendar"], current_db=db)
    assert plants_reference.PATH.read_text("utf-8") == before
    assert not list(store_module.BACKUP_DIR.glob(f"{archive.SAFETY_PREFIX}*")) if store_module.BACKUP_DIR.exists() else True


def test_nothing_selected_or_not_in_the_archive_is_an_error(world, db):
    path = make(world, db=db, include_database=False)
    with pytest.raises(archive.ArchiveError, match="Rien à restaurer"):
        archive.restore_archive(path, [], current_db=db)
    with pytest.raises(archive.ArchiveError, match="Rien à restaurer"):
        archive.restore_archive(path, ["database"], current_db=db)


def test_an_image_that_is_not_an_image_is_skipped(world, db, tmp_path):
    good = make(world, db=db)

    def swap(name, data):
        if name == "illustrations/tomate.png":
            return b"ceci n'est pas une image"
        if name == "manifest.json":
            manifest = json.loads(data)
            for item in manifest["files"]:
                if item["path"] == "illustrations/tomate.png":
                    item.update(size=24, sha256=hashlib.sha256(b"ceci n'est pas une image").hexdigest())
            return json.dumps(manifest)
        return data
    path = rewrite(good, tmp_path / "fake.zip", swap)
    (variety_images.IMAGE_DIR / "tomate.png").unlink()
    report = archive.restore_archive(path, ["illustrations"], current_db=db)
    assert report.restored == {"illustrations": 1} and any("tomate.png" in s for s in report.skipped)
    assert not (variety_images.IMAGE_DIR / "tomate.png").exists()


def test_invalid_settings_in_an_archive_are_ignored():
    assert archive._valid_settings({"date_display": "full", "show_supplier": True, "password_hash": "x", "db_path": "/etc"}) \
        == {"date_display": "full", "show_supplier": True}
    assert archive._valid_settings({"date_display": "nimporte quoi", "show_supplier": "oui"}) == {}
    assert archive._valid_settings("pas un dict") == {}


# ---------------------------------------------------------------- sauvegardes conservées
def test_full_backups_are_kept_on_disk_and_the_oldest_are_pruned(world, db, monkeypatch):
    import os
    monkeypatch.setattr(archive, "KEEP_FULL", 2)
    folder = store_module.BACKUP_DIR
    folder.mkdir(parents=True, exist_ok=True)
    for i in range(3):                                          # anciennes sauvegardes simulées
        old = folder / f"{archive.FULL_PREFIX}2020010{i}-000000.zip"
        old.write_bytes(b"x")
        os.utime(old, (1_600_000_000 + i, 1_600_000_000 + i))
    summary = archive.create_full_backup(db)
    names = sorted(p.name for p in folder.glob(f"{archive.FULL_PREFIX}*.zip"))
    assert len(names) == 2 and summary["path"].name in names and "20200100-000000" not in " ".join(names)
    assert archive.inspect_archive(summary["path"]).ok
    assert not list(folder.glob("*.db"))                       # n'interfère pas avec les sauvegardes de la base seule


def test_stale_uploaded_zips_are_purged(tmp_path):
    import os
    old, recent = tmp_path / ".upload-old.zip", tmp_path / ".upload-new.zip"
    old.write_bytes(b"x"); recent.write_bytes(b"x")
    os.utime(old, (1_600_000_000, 1_600_000_000))
    archive.purge_stale_uploads(tmp_path)
    assert not old.exists() and recent.exists()
