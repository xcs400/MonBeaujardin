import pytest
from datetime import date, datetime

from monbeaujardin.logic import dates


def test_to_display_depuis_iso():
    assert dates.to_display("2026-12-31") == "31-12-2026"
    assert dates.to_display("2026-01-05T10:20:00") == "05-01-2026"
    assert dates.to_display(date(2026, 3, 9)) == "09-03-2026"


def test_to_display_vide_ou_inconnu_est_conserve():
    assert dates.to_display(None) == ""
    assert dates.to_display("") == ""
    assert dates.to_display("S41") == "S41"
    assert dates.to_display("2026-13-45") == "2026-13-45"      # pas une date : rendue telle quelle


@pytest.mark.parametrize("text", ["31-12-2026", "31/12/2026", "31.12.2026", " 31-12-2026 ", "2026-12-31"])
def test_to_iso_accepte_les_saisies_usuelles(text):
    assert dates.to_iso(text) == "2026-12-31"


def test_to_iso_jours_et_mois_sans_zero():
    assert dates.to_iso("1-2-2026") == "2026-02-01"


@pytest.mark.parametrize("text", ["", "31-12-26", "32-01-2026", "29-02-2026", "12-31-2026", "abc", None])
def test_to_iso_refuse_le_reste(text):
    with pytest.raises(ValueError):
        dates.to_iso(text)


def test_aller_retour():
    for iso in ("2026-02-28", "2024-02-29", "2026-12-31"):
        assert dates.to_iso(dates.to_display(iso)) == iso


def test_to_iso_lenient():
    assert dates.to_iso_lenient("31-12-2026") == "2026-12-31"
    assert dates.to_iso_lenient("") == ""
    assert dates.to_iso_lenient("31-02-2026") == "31-02-2026"   # invalide : laissé tel quel, refusé plus loin


def test_format_datetime():
    assert dates.format_datetime(datetime(2026, 12, 31, 14, 5)) == "31-12-2026 14:05"
