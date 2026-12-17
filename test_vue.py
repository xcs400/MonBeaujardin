import views_vue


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
