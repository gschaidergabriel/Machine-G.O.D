import json

from mgd_tube_items import ItemRegistry


def test_registry_persists_items(tmp_path):
    item = {"id": "peertube:9d798b62-bb67-49b2-a253-41063169b7dd", "tags": ["test"]}
    registry = ItemRegistry(tmp_path)
    registry.put_many([item])
    assert json.loads((tmp_path / "items.json").read_text()) == {item["id"]: item}
    copy = ItemRegistry(tmp_path).get(item["id"])
    assert copy == item
    copy["tags"].clear()
    assert registry.get(item["id"]) == item
    assert registry.get("missing") is None


def test_registry_keeps_3000_most_recent_items(tmp_path):
    registry = ItemRegistry(tmp_path)
    registry.put_many({"id": f"dailymotion:x{i}"} for i in range(3000))
    registry.put_many([{"id": "dailymotion:x0", "title": "Updated"}, {"id": "dailymotion:new"}])
    registry = ItemRegistry(tmp_path)
    assert registry.get("dailymotion:x0")["title"] == "Updated"
    assert registry.get("dailymotion:x1") is None
    assert registry.get("dailymotion:new") is not None
