import pytest

import plan_logic
from store import QropError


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
    with pytest.raises(QropError):
        plan_logic.validate_planting(values)
