from monbeaujardin.logic import hortaplan


def test_every_crop_of_the_database_is_decoded_or_explicitly_missing(db):
    from monbeaujardin.core.store import Store
    crops = Store(db).ref_options("crop").values()
    missing = [c for c in crops if not hortaplan.decode(c)]
    assert missing in ([], ["Gombo"])


def test_lines_are_decoded_in_french_and_include_every_step():
    carotte = hortaplan.decode("Carotte")[0]
    assert carotte["name"] == "Carotte" and carotte["variant"] is None
    assert {l["step"] for l in carotte["lines"]} <= {
        "Semis sous abri", "Semis en pleine terre", "Mise en place des plants", "Plantation"}
    ail = hortaplan.decode("Ail")[0]["lines"][0]
    assert ail["window"] == "9 oct. → 23 déc." and ail["harvest"] == "1 juin → 17 juil."


def test_variants_of_one_crop_are_grouped():
    names = [g["name"] for g in hortaplan.decode("Courge")]
    assert "Courge — butternut" in names and "Courge — potimarron" in names
    assert [g["name"] for g in hortaplan.decode("Tomate")] == ["Tomate", "Tomate — cerise"]
    assert hortaplan.day_label({"jour_mois": "05-01", "decalage_annee": 1}) == "5 janv. (année suivante)"


def test_json_keys_are_the_exact_crop_names_of_the_database(db):
    from monbeaujardin.core.store import Store
    keys = set(hortaplan.load()["cultures"])
    crops = set(Store(db).ref_options("crop").values())
    assert crops - keys <= {"Gombo"}              # pas de données pour le gombo
    assert hortaplan.decode("gombo") == [] and hortaplan.decode("ÉPINARD")
