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
