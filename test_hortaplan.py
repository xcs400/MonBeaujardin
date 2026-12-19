import hortaplan


def test_every_crop_of_the_database_is_decoded_or_explicitly_missing(db):
    from store import Store
    crops = Store(db).ref_options("crop").values()
    missing = [c for c in crops if not hortaplan.decode(c)]
    assert missing in ([], ["Gombo"])


def test_lines_are_decoded_in_french_and_include_every_step():
    carottes = hortaplan.decode("Carotte")[0]
    assert carottes["name"] == "Carotte"
    assert {l["step"] for l in carottes["lines"]} <= {
        "Semis sous abri", "Semis en pleine terre", "Mise en place des plants", "Plantation"}
    ail = hortaplan.decode("Ail")[0]["lines"][0]
    assert ail["window"] == "9 oct. → 23 déc." and ail["harvest"] == "1 juin → 17 juil."


def test_several_files_entries_for_one_crop_and_year_offset():
    assert [g["key"] for g in hortaplan.decode("Courge")][:2] == ["courge-butternut", "courge-musquee"]
    assert hortaplan.day_label({"jour_mois": "05-01", "decalage_annee": 1}) == "5 janv. (année suivante)"


def test_plural_and_singular_keys_match_word_by_word():
    assert [g["key"] for g in hortaplan.decode("Chou-fleur")] == ["chou-fleur"]
    assert hortaplan.decode("Gombo") == []
