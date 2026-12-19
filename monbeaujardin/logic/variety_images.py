"""Association des variétés aux illustrations locales, indépendante de la base DBGarden."""
from __future__ import annotations

import hashlib
import ipaddress
import io
import json
import os
import re
import socket
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import urlparse

import requests
from PIL import Image, UnidentifiedImageError
from monbeaujardin.paths import DATA_DIR

IMAGE_DIR = Path(os.environ.get("DBGARDEN_IMAGE_DIR") or
                 DATA_DIR / "illustrations_potager")
MAPPING_FILE = Path(os.environ.get("DBGARDEN_VARIETY_MAPPING") or
                    DATA_DIR / "variety_images.json")
MAX_IMAGE_SIZE = 10 * 1024 * 1024
IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
IMAGE_EXTENSIONS = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp", "GIF": ".gif"}
MAX_IMAGE_PIXELS = 20_000_000
GENERIC_VARIETY_NAMES = {"inconnu", "inconnue", "unknown"}


class ImageMappingError(Exception):
    """Erreur utilisateur concernant le chargement ou l'association d'images."""


def normalize(value: str) -> str:
    value = unicodedata.normalize("NFKD", value.casefold())
    value = "".join(c for c in value if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+", value))


class ImageCatalog:
    def __init__(self, mapping_file: Path | None = None, image_dir: Path | None = None):
        self.mapping_file = mapping_file or MAPPING_FILE
        self.image_dir = image_dir or IMAGE_DIR

    def images(self) -> list[str]:
        if not self.image_dir.exists():
            return []
        try:
            return sorted(
                (p.name for p in self.image_dir.iterdir()
                 if p.is_file() and not p.is_symlink() and p.suffix.lower() in IMAGE_TYPES),
                key=str.casefold,
            )
        except OSError as exc:
            raise ImageMappingError(f"Impossible de lire le dossier d’illustrations : {exc}") from exc

    def mappings(self) -> list[dict[str, str]]:
        if not self.mapping_file.exists():
            return []
        try:
            data = json.loads(self.mapping_file.read_text(encoding="utf-8"))
            mappings = data["mappings"]
            if not isinstance(mappings, list):
                raise ValueError("mappings")
            for entry in mappings:
                if (not isinstance(entry, dict)
                        or not all(isinstance(entry.get(k), str)
                                   for k in ("espece", "variete", "image"))
                        or Path(entry["image"]).name != entry["image"]
                        or entry.get("source", "User") not in ("User", "automatique")):
                    raise ValueError("mapping entry")
                entry.setdefault("source", "User")
            return mappings
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise ImageMappingError(
                f"Le fichier de correspondance des images est illisible : {self.mapping_file.name}"
            ) from exc

    def image_for(self, crop: str, variety: str) -> str | None:
        entry = self._mapping_for(crop, variety)
        return entry["image"] if entry else None

    def source_for(self, crop: str, variety: str) -> str | None:
        entry = self._mapping_for(crop, variety)
        return entry["source"] if entry else None

    def _mapping_for(self, crop: str, variety: str) -> dict[str, str] | None:
        key = (normalize(crop), normalize(variety))
        return next((entry for entry in self.mappings()
                     if (normalize(entry["espece"]), normalize(entry["variete"])) == key), None)

    def display_image(self, crop: str, variety: str) -> str | None:
        entry = self._mapping_for(crop, variety)
        available = set(self.images())
        if entry and entry["image"] in available:
            if (entry["source"] != "automatique"
                    or normalize(variety) not in GENERIC_VARIETY_NAMES):
                return entry["image"]
            suggestion = self.best_match(crop, variety)
            if suggestion:
                if entry["image"] != suggestion:
                    self.set_image(crop, variety, suggestion, source="automatique")
                return suggestion
            return entry["image"]

        suggestion = self.best_match(crop, variety)
        if suggestion:
            if not entry or entry["image"] != suggestion or entry["source"] != "automatique":
                self.set_image(crop, variety, suggestion, source="automatique")
        elif entry:
            self.set_image(crop, variety, None)
        return suggestion

    def set_image(self, crop: str, variety: str, image: str | None,
                  source: str = "User") -> None:
        if source not in ("User", "automatique"):
            raise ImageMappingError("L’origine de l’image doit être « User » ou « automatique ».")
        if image is not None and image not in self.images():
            raise ImageMappingError("L’image sélectionnée n’existe pas dans le dossier d’illustrations.")
        entries = self.mappings()
        key = (normalize(crop), normalize(variety))
        entries = [e for e in entries
                   if (normalize(e["espece"]), normalize(e["variete"])) != key]
        if image:
            entries.append({"espece": crop, "variete": variety, "image": image, "source": source})
        entries.sort(key=lambda e: (normalize(e["espece"]), normalize(e["variete"])))
        tmp = self.mapping_file.with_suffix(self.mapping_file.suffix + ".tmp")
        try:
            self.mapping_file.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps({"mappings": entries}, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")
            tmp.replace(self.mapping_file)
        except OSError as exc:
            tmp.unlink(missing_ok=True)
            raise ImageMappingError(f"Impossible d’enregistrer {self.mapping_file.name} : {exc}") from exc

    def best_match(self, crop: str, variety: str) -> str | None:
        crop_tokens = set(normalize(crop).split())
        generic_variety = normalize(variety) in GENERIC_VARIETY_NAMES
        variety_tokens = set() if generic_variety else set(normalize(variety).split())
        target = normalize(crop if generic_variety else f"{crop} {variety}")
        candidates: list[tuple[float, str]] = []
        for filename in self.images():
            stem = normalize(Path(filename).stem)
            tokens = set(stem.split())
            crop_coverage = len(crop_tokens & tokens) / len(crop_tokens) if crop_tokens else 0
            variety_coverage = (len(variety_tokens & tokens) / len(variety_tokens)
                                if variety_tokens else 0)
            score = (0.45 * variety_coverage + 0.4 * crop_coverage
                     + 0.15 * SequenceMatcher(None, target, stem).ratio())
            candidates.append((score, filename))
        if not candidates:
            return None
        score, filename = max(candidates, key=lambda item: item[0])
        return filename if score >= 0.35 else None

    def save_image(self, crop: str, variety: str, content: bytes) -> str:
        if not content or len(content) > MAX_IMAGE_SIZE:
            raise ImageMappingError("L’image doit peser moins de 10 Mo.")
        extension = self._image_extension(content)
        if not extension:
            raise ImageMappingError("Le fichier reçu n’est pas une image PNG, JPEG, WebP ou GIF valide.")
        slug = normalize(f"{crop}-{variety}").replace(" ", "-")[:70].strip("-") or "legume"
        name = f"{slug}-{hashlib.sha256(content).hexdigest()[:8]}{extension}"
        try:
            self.image_dir.mkdir(parents=True, exist_ok=True)
            image_path = self.image_dir / name
            image_path.write_bytes(content)
        except OSError as exc:
            raise ImageMappingError(f"Impossible d’enregistrer l’image : {exc}") from exc
        try:
            self.set_image(crop, variety, name)
        except ImageMappingError:
            image_path.unlink(missing_ok=True)
            raise
        return name

    def download_image(self, crop: str, variety: str, url: str) -> str:
        try:
            parsed = urlparse(url.strip())
            port = parsed.port
        except ValueError as exc:
            raise ImageMappingError("L’URL de l’image est invalide.") from exc
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
                or port not in (None, 443)):
            raise ImageMappingError("Saisis une URL HTTPS publique d’image (port 443).")
        try:
            addresses = {item[4][0] for item in socket.getaddrinfo(
                parsed.hostname, 443, type=socket.SOCK_STREAM)}
        except OSError as exc:
            raise ImageMappingError("Impossible de résoudre le nom de domaine de l’URL.") from exc
        if not addresses or any(not ipaddress.ip_address(ip).is_global for ip in addresses):
            raise ImageMappingError("L’URL doit pointer vers un serveur public.")
        try:
            with requests.get(url.strip(), stream=True, timeout=15, allow_redirects=False,
                              proxies={"http": "", "https": ""}) as response:
                if response.is_redirect:
                    raise ImageMappingError("L’URL redirige ; utilise directement l’URL finale de l’image.")
                response.raise_for_status()
                length = response.headers.get("content-length")
                if length:
                    try:
                        if int(length) > MAX_IMAGE_SIZE:
                            raise ImageMappingError("L’image téléchargée dépasse la limite de 10 Mo.")
                    except ValueError as exc:
                        raise ImageMappingError("L’URL a renvoyé une taille d’image invalide.") from exc
                content = bytearray()
                for chunk in response.iter_content(64 * 1024):
                    content.extend(chunk)
                    if len(content) > MAX_IMAGE_SIZE:
                        raise ImageMappingError("L’image téléchargée dépasse la limite de 10 Mo.")
        except requests.RequestException as exc:
            raise ImageMappingError(f"Échec du téléchargement de l’image : {exc}") from exc
        return self.save_image(crop, variety, bytes(content))

    @staticmethod
    def _image_extension(content: bytes) -> str | None:
        try:
            with Image.open(io.BytesIO(content)) as image:
                if image.format not in IMAGE_EXTENSIONS or image.width * image.height > MAX_IMAGE_PIXELS:
                    return None
                extension = IMAGE_EXTENSIONS[image.format]
                image.verify()
                return extension
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
            return None
