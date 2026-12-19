from monbeaujardin.core.store import Store


async def test_sheet_offers_bulk_delete(user, db):
    await user.open("/plan")
    user.find(marker="plan-tab-tableur").click()
    await user.should_see("Excel (.xlsx)")
    user.find("Supprimer par lot").click()
    await user.should_see("Sélectionne les séries à supprimer.")
    user.find("Supprimer la sélection").click()
    await user.should_see("Sélectionne au moins une série")


def test_delete_plantings_removes_only_the_selection(db):
    store = Store(db)
    ids = [r["planting_id"] for r in store.location_occupations()]
    chosen = sorted(set(ids))[:2]
    store.delete_plantings(chosen)
    assert all(store.get_planting(i) is None for i in chosen)
    assert store.get_planting(sorted(set(ids))[2]) is not None
