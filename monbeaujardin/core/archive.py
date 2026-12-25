"""Sauvegarde complète : la base de données ET tout ce qui vit en dehors, dans un seul fichier zip.

Contenu d'une sauvegarde (catégories) :

    database             la base DBGarden (copie cohérente par l'API de sauvegarde SQLite)
    reference_calendar   calendrier de référence (plants_de_reference.json)
    mappings             correspondances JSON : images des variétés et prix du marché
    illustrations        images des variétés
    settings             réglages d'affichage (format des dates, fournisseur) : jamais le mot de passe,
                         le secret de session ni le chemin de la base, qui sont propres à chaque installation

Le zip contient un ``manifest.json`` qui liste chaque fichier avec sa taille et son empreinte SHA-256 : une
sauvegarde altérée, incomplète ou fabriquée est refusée avant toute écriture. À la restauration, les chemins
d'écriture viennent de l'application (jamais du nom stocké dans le zip), donc aucun fichier ne peut sortir de
son dossier. Avant de restaurer, l'état actuel est sauvegardé dans un second zip (``avant-restauration-…``).
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import sqlite3
import zipfile
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from monbeaujardin.core import config
from monbeaujardin.core import store as store_module

FORMAT = 1
APPLICATION = "MonBeaujardin"
MAX_UNCOMPRESSED = 600 * 1024 * 1024        # taille cumulée maximale d'un zip à restaurer
MAX_MEMBERS = 5000
KEEP_FULL = 5                                # sauvegardes complètes (et de sécurité) conservées sur le disque
SETTINGS_KEYS = ("date_display", "show_supplier")
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif"}

CATEGORIES = {
    "database": "Base de données",
    "reference_calendar": "Calendrier de référence",
    "mappings": "Correspondances (images des variétés, prix du marché)",
    "illustrations": "Illustrations des variétés",
    "settings": "Réglages d'affichage",
}
CALENDAR_NAME = "calendrier_de_reference/plants_de_reference.json"
MAPPING_NAMES = {"correspondances/variety_images.json": "variety_images", "correspondances/rnm_mapping.json": "rnm"}
SETTINGS_NAME = "reglages/reglages.json"
FULL_PREFIX, SAFETY_PREFIX = "sauvegarde-complete-", "avant-restauration-"


class ArchiveError(Exception):
    """Sauvegarde impossible à créer ou à restaurer (message prêt à afficher)."""


@dataclass
class Inspection:
    ok: bool
    error: str = ""
    created: str = ""
    categories: dict[str, dict] = field(default_factory=dict)       # catégorie → {"count", "size"}
    files: list[dict] = field(default_factory=list)                 # entrées du manifeste


@dataclass
class Report:
    restored: dict[str, int] = field(default_factory=dict)
    skipped: list[str] = field(default_factory=list)
    safety: Path | None = None
    database: Path | None = None
    settings: dict = field(default_factory=dict)


# ---------------------------------------------------------------------------------------------
# Emplacements actuels (lus à chaque appel : les chemins peuvent être redirigés par l'environnement)
# ---------------------------------------------------------------------------------------------
def _json_sources() -> dict[str, Path]:
    from monbeaujardin.logic import plants_reference, marche, variety_images
    return {CALENDAR_NAME: plants_reference.PATH,
            "correspondances/variety_images.json": variety_images.MAPPING_FILE,
            "correspondances/rnm_mapping.json": marche.MAP_FILE}


def _image_dir() -> Path:
    from monbeaujardin.logic import variety_images
    return variety_images.IMAGE_DIR


def _settings() -> dict:
    cfg = config.load()
    return {key: cfg[key] for key in SETTINGS_KEYS if key in cfg}


def _valid_settings(values) -> dict:
    """Réglages d'un zip : seules les clés connues, avec des valeurs plausibles."""
    out = {}
    if isinstance(values, dict):
        if values.get("date_display") in ("week", "full"):
            out["date_display"] = values["date_display"]
        if isinstance(values.get("show_supplier"), bool):
            out["show_supplier"] = values["show_supplier"]
    return out


def safe_image_name(name: str) -> bool:
    """Nom de fichier simple et image reconnue : pas de dossier, pas de « .. », pas de fichier caché."""
    return (bool(name) and len(name) <= 150 and name not in (".", "..") and not name.startswith(".")
            and not re.search(r"[\x00-\x1f/\\]", name) and Path(name).suffix.lower() in IMAGE_SUFFIXES)


def category_of(name: str) -> str | None:
    """Catégorie d'un nom de fichier du zip, ou None s'il n'a pas le droit d'y figurer."""
    if name == CALENDAR_NAME:
        return "reference_calendar"
    if name in MAPPING_NAMES:
        return "mappings"
    if name == SETTINGS_NAME:
        return "settings"
    folder, _, leaf = name.partition("/")
    if folder == "illustrations" and safe_image_name(leaf):
        return "illustrations"
    if folder == "base_de_donnees" and re.fullmatch(r"[\w.\- ]{1,120}\.db", leaf):
        return "database"
    return None


def _sha256(stream) -> tuple[str, int]:
    digest, size = hashlib.sha256(), 0
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(chunk)
        size += len(chunk)
    return digest.hexdigest(), size


# ---------------------------------------------------------------------------------------------
# Création
# ---------------------------------------------------------------------------------------------
def build_archive(dest: Path, *, db_path: Path | None = None, include_database: bool = True) -> dict:
    """Écrit la sauvegarde complète dans ``dest`` (écriture atomique) et rend un résumé."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".tmp")
    entries: list[tuple[str, str, Path | bytes]] = []
    with TemporaryDirectory(prefix="mbj-backup-") as work:
        if include_database and db_path and Path(db_path).is_file():
            copy = Path(work) / Path(db_path).name
            with closing(sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True)) as src, \
                    closing(sqlite3.connect(copy)) as dst:
                src.backup(dst)
            entries.append((f"base_de_donnees/{Path(db_path).name}", "database", copy))
        for name, source in _json_sources().items():
            if source.is_file():
                entries.append((name, category_of(name), source))
        image_dir = _image_dir()
        if image_dir.is_dir():
            for image in sorted(image_dir.iterdir()):
                if image.is_file() and safe_image_name(image.name):
                    entries.append((f"illustrations/{image.name}", "illustrations", image))
        entries.append((SETTINGS_NAME, "settings", json.dumps(_settings(), ensure_ascii=False, indent=1).encode()))

        files, now = [], datetime.now()
        try:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as archive:
                for name, category, source in entries:
                    info = zipfile.ZipInfo(name, date_time=now.timetuple()[:6])
                    info.compress_type = zipfile.ZIP_DEFLATED
                    digest, size = hashlib.sha256(), 0
                    with archive.open(info, "w") as out, (io.BytesIO(source) if isinstance(source, bytes)
                                                          else open(source, "rb")) as reader:
                        for chunk in iter(lambda: reader.read(1024 * 1024), b""):
                            out.write(chunk)
                            digest.update(chunk)
                            size += len(chunk)
                    files.append({"path": name, "category": category, "size": size, "sha256": digest.hexdigest()})
                manifest = {"format": FORMAT, "application": APPLICATION,
                            "created": now.isoformat(timespec="seconds"), "files": files}
                archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=1))
            os.replace(tmp, dest)
        except OSError as exc:
            tmp.unlink(missing_ok=True)
            raise ArchiveError(f"Impossible d'écrire la sauvegarde : {exc}") from exc
    counts: dict[str, int] = {}
    for item in files:
        counts[item["category"]] = counts.get(item["category"], 0) + 1
    return {"path": dest, "files": len(files), "categories": counts, "size": dest.stat().st_size}


def create_full_backup(db_path: Path | None, include_database: bool = True) -> dict:
    """Sauvegarde complète dans le dossier des sauvegardes (les plus anciennes sont supprimées)."""
    folder = store_module.BACKUP_DIR
    summary = build_archive(folder / f"{FULL_PREFIX}{datetime.now():%Y%m%d-%H%M%S}.zip", db_path=db_path,
                            include_database=include_database)
    _prune(folder, FULL_PREFIX)
    return summary


def _prune(folder: Path, prefix: str) -> None:
    for old in sorted(folder.glob(f"{prefix}*.zip"))[:-KEEP_FULL]:
        old.unlink(missing_ok=True)


def purge_stale_uploads(folder: Path, max_age: float = 3600.0) -> None:
    """Supprime les zip téléversés pour une restauration puis abandonnés (fenêtre fermée, navigateur quitté)."""
    now = datetime.now().timestamp()
    for old in Path(folder).glob(".upload-*.zip"):
        try:
            if now - old.stat().st_mtime > max_age:
                old.unlink(missing_ok=True)
        except OSError:
            pass


def list_full_backups() -> list[dict]:
    folder = store_module.BACKUP_DIR
    if not folder.is_dir():
        return []
    files = [f for prefix in (FULL_PREFIX, SAFETY_PREFIX) for f in folder.glob(f"{prefix}*.zip")]
    files.sort(key=lambda f: f.stat().st_mtime, reverse=True)
    return [{"nom": f.name, "taille": f"{f.stat().st_size / 1024 / 1024:.1f} Mo".replace(".", ","),
             "date": datetime.fromtimestamp(f.stat().st_mtime).strftime("%d-%m-%Y %H:%M"),
             "securite": f.name.startswith(SAFETY_PREFIX)} for f in files]


# ---------------------------------------------------------------------------------------------
# Vérification
# ---------------------------------------------------------------------------------------------
def inspect_archive(path: Path) -> Inspection:
    """Vérifie une sauvegarde sans rien écrire : zip lisible, manifeste valide, noms autorisés, tailles et
    empreintes conformes, JSON lisibles. ``ok`` est faux au moindre doute, avec le motif en clair."""
    path = Path(path)
    try:
        if not zipfile.is_zipfile(path):
            return Inspection(False, "Ce fichier n'est pas une archive zip.")
        with zipfile.ZipFile(path) as archive:
            infos = {i.filename: i for i in archive.infolist()}
            if len(infos) > MAX_MEMBERS:
                return Inspection(False, f"Archive refusée : plus de {MAX_MEMBERS} fichiers.")
            if sum(i.file_size for i in infos.values()) > MAX_UNCOMPRESSED:
                return Inspection(False, "Archive refusée : contenu décompressé trop volumineux.")
            if "manifest.json" not in infos:
                return Inspection(False, "Ce n'est pas une sauvegarde MonBeaujardin (manifest.json absent).")
            try:
                manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                return Inspection(False, "Manifeste illisible : la sauvegarde est abîmée.")
            if not isinstance(manifest, dict) or manifest.get("application") != APPLICATION \
                    or not isinstance(manifest.get("files"), list):
                return Inspection(False, "Ce n'est pas une sauvegarde MonBeaujardin.")
            if not isinstance(manifest.get("format"), int) or manifest["format"] > FORMAT:
                return Inspection(False, "Sauvegarde créée par une version plus récente de l'application.")
            categories: dict[str, dict] = {}
            seen = set()
            for item in manifest["files"]:
                name = item.get("path") if isinstance(item, dict) else None
                category = category_of(name) if isinstance(name, str) else None
                if category is None or item.get("category") != category:
                    return Inspection(False, f"Fichier non autorisé dans la sauvegarde : {name!r}.")
                if name in seen or name not in infos:
                    return Inspection(False, f"Fichier manquant ou en double dans la sauvegarde : {name!r}.")
                seen.add(name)
                with archive.open(infos[name]) as stream:
                    digest, size = _sha256(stream)
                if digest != item.get("sha256") or size != item.get("size"):
                    return Inspection(False, f"Fichier altéré ou incomplet : {name}.")
                if category in ("reference_calendar", "mappings", "settings"):
                    try:
                        data = json.loads(archive.read(name).decode("utf-8"))
                    except (ValueError, UnicodeDecodeError):
                        return Inspection(False, f"Fichier JSON illisible : {name}.")
                    if not isinstance(data, dict) or (category == "reference_calendar"
                                                      and not isinstance(data.get("cultures"), dict)):
                        return Inspection(False, f"Contenu inattendu dans {name}.")
                slot = categories.setdefault(category, {"count": 0, "size": 0})
                slot["count"] += 1
                slot["size"] += size
            return Inspection(True, created=str(manifest.get("created", "")), categories=categories,
                              files=[dict(i) for i in manifest["files"]])
    except (zipfile.BadZipFile, OSError, RuntimeError) as exc:
        return Inspection(False, f"Archive illisible : {exc}")


# ---------------------------------------------------------------------------------------------
# Restauration
# ---------------------------------------------------------------------------------------------
def _write_atomic(target: Path, content: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.restore.tmp")
    try:
        tmp.write_bytes(content)
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)


def restore_archive(path: Path, categories: list[str], *, current_db: Path | None = None) -> Report:
    """Restaure les catégories demandées. Rien n'est écrit si la sauvegarde est invalide.

    - l'état actuel est d'abord sauvegardé (``avant-restauration-….zip``) ; échec = restauration annulée ;
    - calendrier, correspondances : le fichier est remplacé ; illustrations : ajoutées ou remplacées, **jamais
      supprimées** ;
    - base de données : la copie restaurée est posée dans le dossier d'import (la base actuelle n'est pas
      touchée) ; c'est à l'appelant de la choisir comme base active (``Report.database``) ;
    - réglages : rendus dans ``Report.settings`` à appliquer par l'appelant.
    """
    path = Path(path)
    inspection = inspect_archive(path)
    if not inspection.ok:
        raise ArchiveError(inspection.error)
    chosen = [c for c in categories if c in inspection.categories]
    if not chosen:
        raise ArchiveError("Rien à restaurer : aucune catégorie sélectionnée n'est dans la sauvegarde.")
    report = Report()
    folder = store_module.BACKUP_DIR
    try:
        safety = build_archive(folder / f"{SAFETY_PREFIX}{datetime.now():%Y%m%d-%H%M%S}.zip", db_path=current_db)
    except ArchiveError as exc:
        raise ArchiveError(f"Restauration annulée : sauvegarde de sécurité impossible ({exc}).") from exc
    report.safety = safety["path"]
    _prune(folder, SAFETY_PREFIX)
    targets = _json_sources()
    expected = {item["path"]: item for item in inspection.files}
    with zipfile.ZipFile(path) as archive:
        for name, item in expected.items():
            category = item["category"]
            if category not in chosen:
                continue
            content = archive.read(name)
            if hashlib.sha256(content).hexdigest() != item["sha256"]:
                report.skipped.append(f"{name} : altéré pendant la lecture")
                continue
            try:
                if category in ("reference_calendar", "mappings"):
                    if name not in targets:            # sauvegarde d'une version antérieure : chemin renommé
                        report.skipped.append(f"{name} : chemin inconnu dans cette version")
                        continue
                    _write_atomic(targets[name], content)
                elif category == "illustrations":
                    from monbeaujardin.logic.variety_images import ImageCatalog
                    if ImageCatalog._image_extension(content) is None:
                        report.skipped.append(f"{name} : image non reconnue")
                        continue
                    _write_atomic(_image_dir() / name.partition("/")[2], content)
                elif category == "settings":
                    report.settings = _valid_settings(json.loads(content.decode("utf-8")))
                elif category == "database":
                    report.database = _restore_database(name, content)
                    if report.database is None:
                        report.skipped.append(f"{name} : base DBGarden non valide")
                        continue
            except OSError as exc:
                report.skipped.append(f"{name} : {exc}")
                continue
            report.restored[category] = report.restored.get(category, 0) + 1
    if "reference_calendar" in report.restored:
        from monbeaujardin.logic import plants_reference
        plants_reference.load.cache_clear()
    return report


def _restore_database(name: str, content: bytes) -> Path | None:
    """Pose la base du zip dans le dossier d'import sous un nom nouveau ; None si ce n'est pas une base valide."""
    folder = store_module.DATABASE_IMPORT_DIR
    folder.mkdir(parents=True, exist_ok=True)
    stem = Path(name).stem
    target = folder / f"{stem}-restauree-{datetime.now():%Y%m%d-%H%M%S}.db"
    index = 2
    while target.exists():
        target = folder / f"{stem}-restauree-{datetime.now():%Y%m%d-%H%M%S}-{index}.db"
        index += 1
    target.write_bytes(content)
    if store_module.Store.check_file(target):
        target.unlink(missing_ok=True)
        return None
    return target
