from monbeaujardin.views import views_vue


def test_one_point_per_plant():
    points = views_vue.plant_positions(4, 0.8, 2, 40)
    assert len(points) == 20
    assert points[0] == (0.2, 0.2)
    assert views_vue.plant_positions(4, 0.8, 2, None) == []


import pytest

from monbeaujardin.logic import plan_logic


@pytest.mark.parametrize("length,rows,spacing,plants", [
    (4, 2, 15, 54), (4, 4, 15, 107), (4, 2, 30, 27), (4, 1, 60, 7), (4, 1, 30, 14), (5, 4, 45, 45),   # cas réels qui différaient
    (4, 2, 40, 20),                                                                                  # longueur multiple de l'espacement
])
def test_points_drawn_equal_plants_computed(length, rows, spacing, plants):
    assert plan_logic.plants_for(length, rows, spacing) == plants
    assert plan_logic.compute_quantities(length, rows, spacing, 0, 1, 1)["plants_needed"] == plants
    assert len(views_vue.plant_positions(length, 0.8, rows, spacing)) == plants


def test_points_always_match_the_quantity_calculation():
    for length in (0.5, 1, 1.7, 3, 4, 4.5, 5, 7.3, 10, 12.25):
        for spacing in (5, 10, 15, 20, 25, 30, 33, 40, 45, 50, 60, 75, 90):
            for rows in (1, 2, 3, 4, 5):
                points = views_vue.plant_positions(length, 0.9, rows, spacing)
                assert len(points) == plan_logic.plants_for(length, rows, spacing), (length, spacing, rows)
                assert all(0 < along < length and 0 < across < 0.9 for along, across in points)


def test_points_are_spread_over_the_rows_with_at_most_one_plant_of_difference():
    points = views_vue.plant_positions(4, 0.8, 4, 15)                        # 107 plants sur 4 rangs
    per_row = [sum(1 for _, across in points if abs(across - (r + .5) * 0.2) < 1e-9) for r in range(4)]
    assert sum(per_row) == 107 and max(per_row) - min(per_row) <= 1 and per_row == [27, 27, 27, 26]


def test_bed_tooltip_shows_the_same_number_as_the_series_quantities():
    bed = {"x": 0, "y": 0, "w": 4, "h": 0.8, "name": "T2R3"}
    series = [{"length": 4, "rows": 2, "spacing_plants": 15, "crop": "Poireau", "variety": "d'hiver",
               "crop_color": "#2e7d32", "planting_id": 1}]
    svg = views_vue.bed_svg(bed, series, lambda item: None)
    assert "4 m · 54 plants" in svg and svg.count("<circle") == 54


@pytest.mark.parametrize("beds", [[4], [4, 2], [5, 5, 3], [1, 1, 1], [0.5, 9.5]])
def test_plants_are_shared_between_beds_and_always_add_up(beds):
    for length in (4, 4.5, 6, 6.3, 10):
        for rows, spacing in ((1, 30), (2, 15), (4, 45)):
            counts = views_vue.plants_per_bed(length, rows, spacing, beds)
            assert sum(counts) == plan_logic.plants_for(length, rows, spacing), (beds, length, rows, spacing)
            assert all(count >= 0 for count in counts)


def test_series_placed_on_whole_meters_still_draws_its_own_plants(db):
    """4,5 m placés depuis le Parcellaire réservent 5 m : les points restent ceux de 4,5 m."""
    import sqlite3
    from monbeaujardin.core.store import Store
    con = sqlite3.connect(db)
    pid, start, spacing, rows = con.execute(
        "SELECT planting_id, substr(planting_date,1,10), spacing_plants, rows FROM planting_view "
        "WHERE planting_id IN (SELECT planting_id FROM planting_location) ORDER BY planting_id LIMIT 1").fetchone()
    con.execute("UPDATE planting SET length = 4.5 WHERE planting_id = ?", (pid,))
    con.execute("UPDATE planting_location SET length = 5 WHERE planting_id = ?", (pid,))
    con.commit(); con.close()
    item = next(i for items in views_vue.plantings_on(Store(db), start).values() for i in items
                if i["planting_id"] == pid)
    assert item["length"] == 5 and item["planted_length"] == pytest.approx(4.5)
    assert item["dots"] == plan_logic.plants_for(4.5, rows, spacing)
    assert len(views_vue.plant_positions(item["planted_length"], 0.8, rows, spacing, item["dots"])) == item["dots"]


def test_stale_reserved_length_does_not_change_the_plants_drawn(db):
    """Longueur de la série modifiée sans mettre à jour la planche (ancien défaut) : la Vue suit la série."""
    import sqlite3
    from monbeaujardin.core.store import Store
    con = sqlite3.connect(db)
    pid, start, spacing, rows = con.execute(
        "SELECT planting_id, substr(planting_date,1,10), spacing_plants, rows FROM planting_view "
        "WHERE planting_id IN (SELECT planting_id FROM planting_location) ORDER BY planting_id LIMIT 1").fetchone()
    con.execute("UPDATE planting SET length = 7 WHERE planting_id = ?", (pid,))          # la planche garde l'ancienne valeur
    con.commit(); con.close()
    item = next(i for items in views_vue.plantings_on(Store(db), start).values() for i in items
                if i["planting_id"] == pid)
    assert item["dots"] == plan_logic.plants_for(7, rows, spacing)
    assert item["planted_length"] <= item["length"]          # jamais dessiné hors de la planche


async def test_vue_tab_draws_the_garden(user, db):
    await user.open("/analyses")
    user.find("Vue").click()
    await user.open("/analyses")
    await user.should_see("Un point = un plant")


def test_arrows_jump_between_changes():
    days = ["2026-03-02", "2026-04-15", "2026-09-01"]
    assert views_vue.next_change(days, "2026-03-02", 1) == "2026-04-15"
    assert views_vue.next_change(days, "2026-05-01", -1) == "2026-04-15"
    assert views_vue.next_change(days, "2026-09-01", 1) is None


async def test_vue_shows_the_week(user, db):
    await user.open("/analyses")
    user.find("Vue").click()
    await user.open("/analyses")
    await user.should_see("Semaine ")
    assert views_vue.change_days(views_vue.appstate.STORE)


def test_overloaded_bed_gets_a_red_frame_and_rate():
    bed = {"x": 0, "y": 0, "w": 0.8, "h": 4}
    assert views_vue.overload_svg(bed, [{"length": 2}, {"length": 2}]) == ""
    out = views_vue.overload_svg(bed, [{"length": 4}, {"length": 1.8}])
    assert "vue-conflict" in out and "145 %" in out


def test_culture_carries_its_series_and_description():
    bed = {"x": 0, "y": 0, "w": 4, "h": 0.8, "name": "A"}
    item = {"planting_id": 7, "length": 4, "rows": 1, "spacing_plants": 100,
            "crop": "Chou", "variety": "Rouge", "crop_color": None}
    out = views_vue.bed_svg(bed, [item], lambda _item: None)
    assert 'data-serie="7"' in out and "Chou — Rouge · 4 m · 4 plants" in out


def test_overloaded_series_stay_to_scale_and_overlap():
    placed = views_vue.segments([4, 1.8], 4)
    assert placed == [(0, 4), (2.2, 1.8)]
    assert views_vue.conflict_zones(placed, 4) == [(2.2, 4)]
    assert views_vue.conflict_zones(views_vue.segments([1, 2], 4), 4) == []
    assert views_vue.conflict_zones(views_vue.segments([5], 4), 4) == [(4, 5)]


def test_perennial_keeps_its_bed_in_the_vue_until_its_end(db):
    from monbeaujardin.core.store import Store
    store = Store(db)
    source = next(r for r in store.location_occupations()
                  if store.get_planting(r["planting_id"])["planting_type"] == 1)
    pid, planting = source["planting_id"], store.get_planting(source["planting_id"])
    start = int(str(planting["planting_date"])[:4])
    store.save_planting({**planting, "perennial_end": f"{start + 2}-10-31",
                         "locations": [{"location_id": r["location_id"], "length": r["length"]}
                                       for r in planting["emplacements"]]}, pid)

    def on(day):
        return any(i["planting_id"] == pid for rows in views_vue.plantings_on(store, day).values()
                   for i in rows)

    assert on(f"{start + 1}-02-01")                 # hors récolte : la planche reste occupée
    assert on(f"{start + 2}-10-30")
    assert not on(f"{start + 2}-11-02")
    assert f"{start + 2}-11-01" in views_vue.change_days(store)
