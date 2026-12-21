import shutil

import pytest

from monbeaujardin.core import store as st
from monbeaujardin.paths import PROJECT_ROOT


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(st, "BACKUP_DIR", tmp_path / "backups")
    path = tmp_path / "db.db"
    shutil.copy(PROJECT_ROOT / "data" / "dbgarden.db", path)
    return st.Store(path)


def test_nom_proche_refuse_et_retrouve(store):
    crop = next(iter(store.ref_options("crop")))
    vid = store.ref_save("variety", {"variety": "Zz Mange-tout"}, parent_id=crop)
    assert store.find_variety(crop, "zz mangetout") == vid
    with pytest.raises(st.DBGardenError):
        store.ref_save("variety", {"variety": "ZZ MANGETOUT"}, parent_id=crop)
    store.ref_save("variety", {"variety": "zz mangetout"}, item_id=vid)


def test_fusion(store):
    with store.read() as con:
        source, crop = con.execute(
            "SELECT v.variety_id, v.crop_id FROM planting JOIN variety v USING (variety_id)").fetchone()
        count = con.execute("SELECT COUNT(*) FROM planting WHERE variety_id=?", (source,)).fetchone()[0]
    target = store.ref_save("variety", {"variety": "Zz cible"}, parent_id=crop)
    assert store.merge_varieties(source, target) == count
    assert source not in [r["variety_id"] for r in store.ref_list("variety", crop)]
    with pytest.raises(st.DBGardenError):
        store.merge_varieties(target, target)
