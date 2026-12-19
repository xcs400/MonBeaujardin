import io
import json

import pytest
from PIL import Image

from monbeaujardin.logic.variety_images import ImageCatalog, ImageMappingError


buffer = io.BytesIO()
Image.new("RGB", (2, 2), "green").save(buffer, format="PNG")
PNG = buffer.getvalue()


def test_suggests_image_from_species_and_variety_names(tmp_path):
    images = tmp_path / "illustrations"
    images.mkdir()
    (images / "courgette_adrielle.png").write_bytes(PNG)
    (images / "tomate.png").write_bytes(PNG)
    catalog = ImageCatalog(tmp_path / "mappings.json", images)

    assert catalog.best_match("Courgette", "Adrielle F1") == "courgette_adrielle.png"
    assert catalog.best_match("Tomate", "Cerise") == "tomate.png"


def test_generic_variety_name_does_not_match_another_species_image(tmp_path):
    images = tmp_path / "illustrations"
    images.mkdir()
    (images / "tomate-inconnu-abcdef12.png").write_bytes(PNG)
    (images / "courgette.png").write_bytes(PNG)
    catalog = ImageCatalog(tmp_path / "mappings.json", images)

    assert catalog.display_image("Courgette", "Inconnu") == "courgette.png"


def test_generic_variety_repairs_a_cross_species_automatic_mapping(tmp_path):
    images = tmp_path / "illustrations"
    images.mkdir()
    (images / "tomate-inconnu-abcdef12.png").write_bytes(PNG)
    (images / "courgette.png").write_bytes(PNG)
    mapping_file = tmp_path / "mappings.json"
    mapping_file.write_text(json.dumps({"mappings": [{
        "espece": "Courgette",
        "variete": "Inconnu",
        "image": "tomate-inconnu-abcdef12.png",
        "source": "automatique",
    }]}), encoding="utf-8")
    catalog = ImageCatalog(mapping_file, images)

    assert catalog.display_image("Courgette", "Inconnu") == "courgette.png"
    assert catalog.image_for("Courgette", "Inconnu") == "courgette.png"


def test_manual_mapping_overrides_and_can_restore_automatic_suggestion(tmp_path):
    images = tmp_path / "illustrations"
    images.mkdir()
    (images / "tomate.png").write_bytes(PNG)
    (images / "tomate_cerise.png").write_bytes(PNG)
    catalog = ImageCatalog(tmp_path / "mappings.json", images)

    catalog.set_image("Tomate", "Cerise", "tomate.png")
    assert catalog.image_for("TOMATE", "cerise") == "tomate.png"
    assert catalog.source_for("Tomate", "Cerise") == "User"
    catalog.set_image("Tomate", "Cerise", None)
    assert catalog.image_for("Tomate", "Cerise") is None
    assert json.loads(catalog.mapping_file.read_text(encoding="utf-8")) == {"mappings": []}


def test_automatic_suggestion_is_saved_and_marked_automatic(tmp_path):
    images = tmp_path / "illustrations"
    images.mkdir()
    (images / "tomate_cerise.png").write_bytes(PNG)
    catalog = ImageCatalog(tmp_path / "mappings.json", images)

    assert catalog.display_image("Tomate", "Cerise") == "tomate_cerise.png"
    assert catalog.source_for("Tomate", "Cerise") == "automatique"
    assert json.loads(catalog.mapping_file.read_text(encoding="utf-8")) == {
        "mappings": [{
            "espece": "Tomate",
            "variete": "Cerise",
            "image": "tomate_cerise.png",
            "source": "automatique",
        }]
    }


def test_automatic_suggestions_preserve_legacy_user_mappings(tmp_path):
    images = tmp_path / "illustrations"
    images.mkdir()
    (images / "tomate.png").write_bytes(PNG)
    (images / "aubergine.png").write_bytes(PNG)
    mapping_file = tmp_path / "mappings.json"
    mapping_file.write_text(json.dumps({"mappings": [{
        "espece": "Tomate", "variete": "Cerise", "image": "tomate.png",
    }]}), encoding="utf-8")
    catalog = ImageCatalog(mapping_file, images)

    assert catalog.display_image("Aubergine", "Longue") == "aubergine.png"
    entries = json.loads(mapping_file.read_text(encoding="utf-8"))["mappings"]

    assert next(e for e in entries if e["espece"] == "Tomate")["source"] == "User"
    assert next(e for e in entries if e["espece"] == "Aubergine")["source"] == "automatique"


def test_saving_uploaded_image_creates_a_safe_name_and_mapping(tmp_path):
    catalog = ImageCatalog(tmp_path / "mappings.json", tmp_path / "illustrations")

    name = catalog.save_image("Courgette", "../../Adrielle", PNG)

    assert "/" not in name
    assert (catalog.image_dir / name).read_bytes() == PNG
    assert catalog.image_for("Courgette", "../../Adrielle") == name


@pytest.mark.parametrize("content", [b"", b"not an image", b"\x89PNG\r\n\x1a\n"])
def test_rejects_invalid_image_data(tmp_path, content):
    catalog = ImageCatalog(tmp_path / "mappings.json", tmp_path / "illustrations")

    with pytest.raises(ImageMappingError):
        catalog.save_image("Tomate", "Cerise", content)


def test_rejects_mapping_to_missing_image(tmp_path):
    catalog = ImageCatalog(tmp_path / "mappings.json", tmp_path / "illustrations")

    with pytest.raises(ImageMappingError, match="n’existe pas"):
        catalog.set_image("Tomate", "Cerise", "../secret.png")


def test_downloads_public_https_image_and_maps_it(tmp_path, monkeypatch):
    from monbeaujardin.logic import variety_images

    class Response:
        headers = {"content-length": str(len(PNG))}
        is_redirect = False

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def raise_for_status(self):
            return None

        def iter_content(self, _):
            yield PNG

    monkeypatch.setattr(
        variety_images.socket, "getaddrinfo",
        lambda *_args, **_kwargs: [(None, None, None, None, ("93.184.216.34", 443))],
    )
    monkeypatch.setattr(variety_images.requests, "get", lambda *_args, **_kwargs: Response())
    catalog = ImageCatalog(tmp_path / "mappings.json", tmp_path / "illustrations")

    image = catalog.download_image("Tomate", "Cerise", "https://example.test/tomate.png")

    assert (catalog.image_dir / image).read_bytes() == PNG
    assert catalog.image_for("Tomate", "Cerise") == image


def test_download_rejects_private_addresses_before_request(tmp_path, monkeypatch):
    from monbeaujardin.logic import variety_images

    monkeypatch.setattr(
        variety_images.socket, "getaddrinfo",
        lambda *_args, **_kwargs: [(None, None, None, None, ("127.0.0.1", 443))],
    )
    catalog = ImageCatalog(tmp_path / "mappings.json", tmp_path / "illustrations")

    with pytest.raises(ImageMappingError, match="serveur public"):
        catalog.download_image("Tomate", "Cerise", "https://example.test/tomate.png")
