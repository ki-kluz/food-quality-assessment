from app.matches import match


def test_group_by_recognized_id():
    items = [dict(id=i, parent_item_id=None, ingredient_id=1, name=name, ingredient="e211")
             for i, name in enumerate(["e211", "бензоат натрия"])]
    assert match([], {}) == {"state": "unavailable"}
    reasons = [{"kind": "unwanted", "name": "e211"}]
    assert match(items, {1: reasons})["matches"] == [{"id": 1, "name": "e211", "reasons": reasons}]
