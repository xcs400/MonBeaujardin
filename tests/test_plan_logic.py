import pytest

from monbeaujardin.logic import plan_logic
from monbeaujardin.core.store import DBGardenError


def test_compute_dates():
    assert plan_logic.compute_dates(2, "2022-05-15", 75, 78, 60) == {
        "sowing": "2022-03-01",
        "planting": "2022-05-15",
        "beg_harvest": "2022-08-01",
        "end_harvest": "2022-09-30",
    }
    direct = plan_logic.compute_dates(1, "2022-05-15", 0, 78, 60)
    assert direct["sowing"] == direct["planting"]
    bought = plan_logic.compute_dates(3, "2022-05-15", 75, 78, 60)
    assert bought["sowing"] is None


def test_compute_quantities():
    q = plan_logic.compute_quantities(4, 1, 80, 0, 3, 2)
    assert q == {"plants_needed": 5, "plants_to_start": 5, "seeds_number": 15}


@pytest.mark.parametrize("changes", [
    {"variety_id": None},
    {"planting_type": 4},
    {"dtm": -1},
    {"harvest_window": -1},
    {"dtt": -1},
    {"length": -1},
    {"rows": 0},
    {"length": 4, "spacing_plants": 0},
    {"planting_date": "pas une date"},
    {"estimated_gh_loss": 100, "planting_type": 2},
])
def test_validate_planting_errors(changes):
    values = {
        "crop_id": 1,
        "variety_id": 1,
        "planting_type": 1,
        "dtm": 30,
        "harvest_window": 10,
        "dtt": 0,
        "length": 4,
        "rows": 1,
        "spacing_plants": 20,
        "estimated_gh_loss": 0,
        "planting_date": "2022-05-15",
    }
    values.update(changes)
    with pytest.raises(DBGardenError):
        plan_logic.validate_planting(values)


# ---------------------------------------------------------------- diagramme
def _row(**kw):
    base = {"planting_id": 1, "crop": "Tomate", "variety": "Cerise", "planting_type": 2,
            "sowing_date": "2022-03-01", "planting_date": "2022-05-15",
            "beg_harvest_date": "2022-08-01", "end_harvest_date": "2022-09-30"}
    return {**base, **kw}


def test_bar_segments_nursery_growth_harvest():
    kinds = [s["kind"] for s in plan_logic.bar_segments(_row(), 2022)]
    assert kinds == ["pepiniere", "croissance", "recolte"]
    assert [s["kind"] for s in plan_logic.bar_segments(_row(planting_type=1), 2022)] == [
        "croissance", "recolte"]


def test_bar_segments_clipped_and_outside_year():
    straddle = plan_logic.bar_segments(_row(end_harvest_date="2023-02-01"), 2022)
    assert straddle[-1]["x1"] == 1.0
    assert plan_logic.bar_segments(_row(), 2025) == []


def test_svg_uses_crop_color_without_location_column():
    svg = plan_logic.build_plan_svg(
        [_row(crop_color="#804020", emplacements="P1 & P2")], 2022, "2022-01-01")
    assert 'stroke="#804020"' in svg                # pépinière : trait fin à la couleur de la culture
    assert 'fill="#804020"' in svg
    assert 'fill="#462312"' in svg
    assert f'width="{900}"' in svg
    assert "P1 &amp; P2" not in svg                     # la planche est affichée à côté du libellé


def test_svg_months_today_and_leap_year():
    svg = plan_logic.build_plan_svg([_row()], 2024, "2024-06-15")
    for label in ("janv.", "févr.", "mars", "avr.", "mai", "juin",
                  "juil.", "août", "sept.", "oct.", "nov.", "déc."):
        assert label in svg
    assert "#d32f2f" in svg                      # ligne « aujourd'hui »
    assert "#d32f2f" not in plan_logic.build_plan_svg([_row()], 2024, "2023-06-15")


def test_svg_escapes_text_once():
    svg = plan_logic.build_plan_svg([_row(crop="<script>x</script> & Co")], 2022, "2022-01-01")
    assert "<script>" not in svg
    assert "&lt;script&gt;" in svg and "&amp;amp;" not in svg     # pas de double échappement
    assert f'height="{plan_logic.HEADER_HEIGHT + 22}"' in svg


# ---------------------------------------------------------------- note de préremplissage
def test_sale_defaults_note():
    src = {"variety": "Rothild", "year": 2022, "same_variety": True}
    assert plan_logic.sale_defaults_note(None) == ""
    assert plan_logic.sale_defaults_note(
        {"price_source": src, "yield_source": src}) == "Prérempli d'après Rothild (2022)."
    other = {"variety": "Grelot", "year": None, "same_variety": False}
    assert plan_logic.sale_defaults_note({"price_source": src, "yield_source": other}) == (
        "Prérempli : prix d'après Rothild (2022) · rendement d'après Grelot, même espèce.")
    assert plan_logic.sale_defaults_note({"price_source": None, "yield_source": other}) == (
        "Prérempli : rendement d'après Grelot, même espèce.")
    assert plan_logic.sale_defaults_note({"price_source": None, "yield_source": None}) == ""


def test_culture_defaults_note():
    src = {"variety": "Rothild", "year": 2022, "same_variety": True}
    other = {"variety": "Grelot", "year": None, "same_variety": False}
    assert plan_logic.culture_defaults_note(None) == ""
    assert plan_logic.culture_defaults_note({"source": src, "completed": {}}) == (
        "Calendrier et implantation préremplis d'après Rothild (2022).")
    assert plan_logic.culture_defaults_note({"source": other, "completed": {
        "harvest_window": src, "dtm": other}}) == (
        "Calendrier et implantation préremplis d'après Grelot, même espèce. Complété : "
        "fenêtre de récolte d'après Rothild (2022) · jours jusqu'à récolte d'après Grelot, même espèce.")


# ---------------------------------------------------------------- repiquage optionnel
def _valid_values(**kw):
    base = {"crop_id": 29, "variety_id": 34, "unit_id": 1, "planting_type": 2, "dtt": 40,
            "dtm": 60, "harvest_window": 30, "length": 4, "rows": 1, "spacing_plants": 80,
            "planting_date": "2022-06-01"}
    return {**base, **kw}


@pytest.mark.parametrize("repot", [None, "", 0, 1, 20, 40, "15"])
def test_validate_accepts_optional_repotting(repot):
    plan_logic.validate_planting(_valid_values(repot_days=repot))


@pytest.mark.parametrize("repot", [-3, 41, "abc"])
def test_validate_refuses_bad_repotting(repot):
    with pytest.raises(DBGardenError):
        plan_logic.validate_planting(_valid_values(repot_days=repot))


def test_validate_ignores_repotting_for_other_types():
    plan_logic.validate_planting(_valid_values(planting_type=1, dtt=0, repot_days=99))


def test_svg_draws_a_dot_on_the_nursery_line_at_repotting_date():
    svg = plan_logic.build_plan_svg([_row(repot_date="2022-04-10")], 2022, "2022-01-01")
    assert svg.count("<circle") == 1
    assert "Repiquage S14 : 10-04-2022" in svg
    assert "<circle" not in plan_logic.build_plan_svg([_row()], 2022, "2022-01-01")


@pytest.mark.parametrize("repot_date", ["2022-02-01", "2022-06-30", "2023-04-10", "n'importe quoi"])
def test_svg_ignores_repotting_outside_the_nursery_phase(repot_date):
    svg = plan_logic.build_plan_svg([_row(repot_date=repot_date)], 2022, "2022-01-01")
    assert "<circle" not in svg


def test_group_by_parcel_adds_one_separator_per_parcel():
    rows = [{"planting_id": i} for i in (1, 2, 3, 4)]
    places = {1: [("Centre", "T1R10")], 2: [("Centre", "T1R2")], 3: [("Parcelle Bas", "B1")]}
    out = plan_logic.group_by_parcel(rows, places)
    assert [r.get("separator") or r["planting_id"] for r in out] == [
        "Parcelle Centre", 2, 1, "Parcelle Bas", 3, "Sans parcelle", 4]


async def test_plan_can_be_sorted_by_parcel(user, db):
    from nicegui import ui
    await user.open("/plan")
    select = next(s for s in user.find(kind=ui.select).elements if "parcelle" in s.options)
    select.set_value("parcelle")
    await user.should_see("Parcelle ")
    await user.should_see("34 série(s)")
    await user.should_see("Planche")
