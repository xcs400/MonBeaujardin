import math

import pytest

from monbeaujardin.logic import parcel_logic
from monbeaujardin.core.store import DBGardenError


@pytest.fixture
def tree():
    rows = [
        {"location_id": 1, "name": "Jardin", "parent_id": None,
         "bed_length": 12, "bed_width": 8},
        {"location_id": 2, "name": "A", "parent_id": 1,
         "bed_length": 4, "bed_width": 1},
        {"location_id": 3, "name": "B", "parent_id": 1,
         "bed_length": 4, "bed_width": 1},
        {"location_id": 4, "name": "C", "parent_id": 1,
         "bed_length": 4, "bed_width": 1},
        {"location_id": 5, "name": "Autre", "parent_id": None,
         "bed_length": None, "bed_width": 1},
    ]
    return parcel_logic.build_tree(rows)


def test_names_and_seasons():
    assert parcel_logic.generate_names("3", 4) == ["3", "4", "5", "6"]
    assert parcel_logic.generate_names("SA", 3) == ["SA", "SB", "SC"]
    assert parcel_logic.generate_names("Planche", 2) == ["Planche 1", "Planche 2"]
    assert parcel_logic.season_range(2024, 0) == ("2024-01-01", "2024-03-31")
    assert parcel_logic.season_range(2024, 1) == ("2024-04-01", "2024-06-30")
    with pytest.raises(DBGardenError, match="lettres"):
        parcel_logic.generate_names("Z", 2)


def test_tree_area_links_and_cycles(tree):
    root = tree[0]
    assert root["area"] == 12
    assert root["area"] != root["bed_length"] * root["bed_width"]
    assert parcel_logic.leaves_under(tree, 1) == [2, 3, 4]
    assert parcel_logic.linked(tree, 1, 2)
    assert not parcel_logic.linked(tree, 2, 3)
    assert parcel_logic.following_siblings(tree, 2) == [3, 4]
    cyclic = parcel_logic.build_tree([
        {"location_id": 10, "parent_id": 11},
        {"location_id": 11, "parent_id": 10},
    ])
    assert cyclic == []


def test_free_length_and_distribution(tree):
    occupied = [{"planting_id": 7, "location_id": 2, "length": 3,
                 "start": "2024-01-01", "end": "2024-01-31"}]
    assert parcel_logic.free_length(tree, occupied, 2, "2024-01-01", "2024-01-31") == 1
    assert parcel_logic.free_length(tree, occupied, 2, "2024-02-01", "2024-02-28") == 4
    assert math.isinf(parcel_logic.free_length(tree, [], 5, "2024-01-01", "2024-01-31"))
    assert parcel_logic.distribute(tree, [], {
        "planting_id": 8, "length": 6, "start": "2024-01-01",
        "end": "2024-01-31", "existing": [],
    }, 1) == [{"location_id": 2, "length": 4}, {"location_id": 3, "length": 2}]
    assert parcel_logic.distribute(tree, [], {
        "planting_id": 8, "length": 6, "start": "2024-01-01",
        "end": "2024-01-31", "existing": [],
    }, 2, following=True) == [{"location_id": 2, "length": 4}, {"location_id": 3, "length": 2}]
    with pytest.raises(DBGardenError, match="manque 8 m"):
        parcel_logic.distribute(tree, [], {
            "planting_id": 8, "length": 20, "start": "2024-01-01",
            "end": "2024-01-31", "existing": [],
        }, 1)


def test_capacity_and_rotation(tree):
    data = [
        {"planting_id": 1, "location_id": 2, "length": 3, "start": "2022-01-01",
         "end": "2022-02-01", "family_id": 4, "family": "Solanacées", "interval": 4},
        {"planting_id": 2, "location_id": 2, "length": 3, "start": "2022-01-15",
         "end": "2022-02-15", "family_id": 4, "family": "Solanacées", "interval": 4},
        {"planting_id": 3, "location_id": 1, "length": 1, "start": "2025-01-01",
         "end": "2025-02-01", "family_id": 4, "family": "Solanacées", "interval": 4},
    ]
    capacity = parcel_logic.capacity_conflicts(tree, data)
    assert len(capacity) == 1 and capacity[0]["location_id"] == 2
    rotation = parcel_logic.rotation_conflicts(tree, data)
    assert any(r["planting_id"] == 3 and r["previous_planting_id"] == 1 for r in rotation)
    data.append({**data[0], "planting_id": 4, "start": "2026-01-01", "end": "2026-02-01"})
    assert not any(r["planting_id"] == 4 and r["previous_planting_id"] == 1
                   for r in parcel_logic.rotation_conflicts(tree, data))


def test_occupation_svg_has_fixed_rows_and_escapes_text(tree):
    svg = parcel_logic.build_occupation_svg(
        [{"location_id": 2, "bed_length": 4}],
        [
            {"location_id": 2, "planting_id": 1, "length": 3,
             "start": "2024-01-01", "end": "2024-02-01",
             "crop": "<script>", "variety": "V1"},
            {"location_id": 2, "planting_id": 2, "length": 3,
             "start": "2024-01-15", "end": "2024-02-15",
             "crop": "Laitue", "variety": "V2"},
            {"location_id": 2, "planting_id": 3, "length": 1,
             "start": "2023-01-01", "end": "2023-02-01", "crop": "hors année"},
        ],
        2024, "2024-01-10", row_height=22,
    )
    assert f'height="{parcel_logic.OCCUPATION_HEADER_HEIGHT + 22}"' in svg
    assert svg.count("<title>") == 2
    assert "&lt;script&gt;" in svg and "<script>" not in svg
    assert 'stroke="#d32f2f"' in svg
    assert "janv." in svg and "déc." in svg


def test_parcel_calendar_header_shows_months_and_iso_weeks():
    svg = parcel_logic.build_parcel_calendar_header_svg(2024)
    assert "janv." in svg and "déc." in svg
    assert "S01" in svg and "S52" in svg


def test_occupation_span_clips_to_calendar_year():
    assert parcel_logic.occupation_span("2023-12-20", "2024-01-11", 2024) == (
        0.0, 10 / 366)
    assert parcel_logic.occupation_span("2023-01-01", "2023-02-01", 2024) is None


def test_season_shade_fractions_and_svg():
    a, b = parcel_logic.season_shade(2023, 0)            # hiver : janvier → mars
    assert a == 0 and round(b * 365) == 90
    a, b = parcel_logic.season_shade(2024, 3)            # automne : octobre → décembre, année bissextile
    assert round(a * 366) == 274 and b == 1
    assert 'class="season-shade"' in parcel_logic.build_parcel_calendar_header_svg(2023, 900, (0.25, 0.5))
    assert 'x="225.00" y="0" width="225.00"' in parcel_logic.build_parcel_calendar_row_grid_svg(
        2023, 900, 30, (0.25, 0.5))
    assert "season-shade" not in parcel_logic.build_parcel_calendar_row_grid_svg(2023, 900, 30)


def _placement(*lengths):
    return [{"location_id": i + 1, "length": n} for i, n in enumerate(lengths)]


def test_resize_placements_grows_and_shrinks_from_the_last_bed():
    assert parcel_logic.resize_placements(_placement(4, 2), 7) == _placement(4, 3)      # la dernière planche s'allonge
    assert parcel_logic.resize_placements(_placement(4, 2), 5) == _placement(4, 1)
    assert parcel_logic.resize_placements(_placement(4, 2), 4) == _placement(4)         # planche tombée à 0 : retirée
    assert parcel_logic.resize_placements(_placement(4, 2), 3) == _placement(3)         # on remonte sur la précédente
    assert parcel_logic.resize_placements(_placement(4, 2), 6) == _placement(4, 2)      # inchangé
    assert parcel_logic.resize_placements(_placement(5), 4.5) == _placement(4.5)


def test_resize_placements_does_not_modify_its_input_and_ignores_empty_requests():
    source = _placement(4, 2)
    parcel_logic.resize_placements(source, 9)
    assert source == _placement(4, 2)
    assert parcel_logic.resize_placements([], 5) == [] and parcel_logic.resize_placements(source, 0) == source
