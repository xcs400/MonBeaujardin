from monbeaujardin.views import views_vue


def test_one_point_per_plant():
    points = views_vue.plant_positions(4, 0.8, 2, 40)
    assert len(points) == 20
    assert points[0] == (0.2, 0.2)
    assert views_vue.plant_positions(4, 0.8, 2, None) == []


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
