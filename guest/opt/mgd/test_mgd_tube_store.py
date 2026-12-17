#!/usr/bin/env python3
"""Contract tests for mgd_tube_store.py (stdlib only)."""
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_tube_store as S


def mk_store():
    d = tempfile.mkdtemp()
    return S.Store(d), d


def mk_video(**kw):
    defaults = {
        "id": "youtube:abc123",
        "title": "Python tutorial",
        "channel": "CodeWithMe",
        "duration": 600,
        "thumb": "https://i.ytimg.com/vi/abc123/mqdefault.jpg",
        "source": "youtube",
        "url": "https://youtube.com/watch?v=abc123",
    }
    defaults.update(kw)
    return defaults


def test_playlists_builtin_exist():
    store, _ = mk_store()
    pls = store.list_playlists()
    ids = {p["id"] for p in pls}
    assert "watch_later" in ids
    assert "liked" in ids
    wl = next(p for p in pls if p["id"] == "watch_later")
    assert wl["name"] == "Watch Later"
    assert wl["items"] == []


def test_playlist_name_validation():
    store, _ = mk_store()
    # valid names
    p = store.create_playlist("My Playlist")
    assert p["name"] == "My Playlist"
    store.create_playlist("A" * 80)
    # invalid names
    try:
        store.create_playlist("")
        assert False
    except ValueError:
        pass
    try:
        store.create_playlist(" " * 5)
        assert False
    except ValueError:
        pass
    try:
        store.create_playlist("A" * 81)
        assert False
    except ValueError:
        pass


def test_playlist_create_list_rename_delete():
    store, _ = mk_store()
    created = store.create_playlist("Test Playlist")
    assert created["name"] == "Test Playlist"
    assert created["id"].startswith("test_playlist")
    pls = store.list_playlists()
    assert any(pl["id"] == created["id"] for pl in pls)
    # rename
    store.rename_playlist(created["id"], "Renamed")
    pls = store.list_playlists()
    found = next(pl for pl in pls if pl["id"] == created["id"])
    assert found["name"] == "Renamed"
    # delete
    store.delete_playlist(created["id"])
    pls = store.list_playlists()
    assert not any(pl["id"] == created["id"] for pl in pls)


def test_playlist_builtin_cannot_rename_or_delete():
    store, _ = mk_store()
    try:
        store.rename_playlist("watch_later", "New Name")
        assert False
    except KeyError:
        pass
    try:
        store.delete_playlist("watch_later")
        assert False
    except KeyError:
        pass
    try:
        store.rename_playlist("liked", "New Name")
        assert False
    except KeyError:
        pass
    try:
        store.delete_playlist("liked")
        assert False
    except KeyError:
        pass


def test_add_to_playlist_dedupe_and_cap():
    store, _ = mk_store()
    p = store.create_playlist("Test")
    vid = mk_video()
    store.add_to_playlist(p["id"], vid)
    store.add_to_playlist(p["id"], vid)  # duplicate
    pl = next(x for x in store.list_playlists() if x["id"] == p["id"])
    assert len(pl["items"]) == 1
    # add different videos up to cap
    for i in range(505):
        store.add_to_playlist(p["id"], mk_video(id=f"vid:{i}", title=f"Video {i}"))
    pl = next(x for x in store.list_playlists() if x["id"] == p["id"])
    assert len(pl["items"]) == 500  # capped


def test_remove_from_playlist():
    store, _ = mk_store()
    p = store.create_playlist("Test")
    vid = mk_video()
    store.add_to_playlist(p["id"], vid)
    store.remove_from_playlist(p["id"], vid["id"])
    pl = next(x for x in store.list_playlists() if x["id"] == p["id"])
    assert pl["items"] == []


def test_playlist_keyerror_unknown_id():
    store, _ = mk_store()
    try:
        store.add_to_playlist("nonexistent", mk_video())
        assert False
    except KeyError:
        pass
    try:
        store.remove_from_playlist("nonexistent", "vid")
        assert False
    except KeyError:
        pass
    try:
        store.rename_playlist("nonexistent", "Name")
        assert False
    except KeyError:
        pass
    try:
        store.delete_playlist("nonexistent")
        assert False
    except KeyError:
        pass


def test_video_validation():
    store, _ = mk_store()
    p = store.create_playlist("Test")
    try:
        store.add_to_playlist(p["id"], {"id": "1"})  # missing fields
        assert False
    except ValueError:
        pass
    # valid video
    store.add_to_playlist(p["id"], mk_video())


def test_history_newest_first():
    store, _ = mk_store()
    v1 = mk_video(id="1", title="First")
    v2 = mk_video(id="2", title="Second")
    v3 = mk_video(id="3", title="Third")
    store.add_history(v1)
    time.sleep(0.01)
    store.add_history(v2)
    time.sleep(0.01)
    store.add_history(v3)
    hist = store.history()
    assert hist[0]["id"] == "3"
    assert hist[1]["id"] == "2"
    assert hist[2]["id"] == "1"


def test_history_dedupe_and_cap():
    store, _ = mk_store()
    vid = mk_video()
    for _ in range(5):
        store.add_history(vid)
    hist = store.history()
    assert len(hist) == 1
    # add up to cap
    for i in range(505):
        store.add_history(mk_video(id=f"h{i}", title=f"Hist {i}"))
    hist = store.history()
    assert len(hist) == 500


def test_remove_history():
    store, _ = mk_store()
    vid = mk_video()
    store.add_history(vid)
    store.remove_history(vid["id"])
    assert store.history() == []


def test_clear_history():
    store, _ = mk_store()
    store.add_history(mk_video(id="1"))
    store.add_history(mk_video(id="2"))
    store.clear_history()
    assert store.history() == []


def test_subscriptions():
    store, _ = mk_store()
    assert store.subs() == []
    store.subscribe("UC123", "Channel One")
    store.subscribe("UC456", "Channel Two")
    subs = store.subs()
    assert len(subs) == 2
    assert {"channel_id": "UC123", "name": "Channel One"} in subs
    store.unsubscribe("UC123")
    subs = store.subs()
    assert len(subs) == 1
    assert subs[0]["channel_id"] == "UC456"


def test_subscribe_validation():
    store, _ = mk_store()
    try:
        store.subscribe("", "Name")
        assert False
    except ValueError:
        pass
    try:
        store.subscribe("UC123", "")
        assert False
    except ValueError:
        pass
    try:
        store.subscribe("UC123", "  ")
        assert False
    except ValueError:
        pass


def test_unsubscribe_keyerror():
    store, _ = mk_store()
    try:
        store.unsubscribe("nonexistent")
        assert False
    except KeyError:
        pass


def test_settings_defaults():
    store, _ = mk_store()
    s = store.get_settings()
    assert s == {"langs": [], "ui_lang": "en", "onion_enabled": False, "learning": True}


def test_set_settings_valid():
    store, _ = mk_store()
    store.set_settings({"langs": ["en", "de"], "ui_lang": "de", "onion_enabled": True, "learning": False})
    s = store.get_settings()
    assert s["langs"] == ["en", "de"]
    assert s["ui_lang"] == "de"
    assert s["onion_enabled"] is True
    assert s["learning"] is False


def test_set_settings_invalid_keys():
    store, _ = mk_store()
    try:
        store.set_settings({"invalid_key": "value"})
        assert False
    except ValueError:
        pass


def test_set_settings_langs_validation():
    store, _ = mk_store()
    try:
        store.set_settings({"langs": "en"})
        assert False
    except ValueError:
        pass
    try:
        store.set_settings({"langs": ["en", "de", "fr", "es", "it", "pt", "ru", "ja", "ko", "zh", "ar"]})  # 11 items
        assert False
    except ValueError:
        pass
    try:
        store.set_settings({"langs": ["eng"]})  # not 2-letter
        assert False
    except ValueError:
        pass
    # valid
    store.set_settings({"langs": ["en", "de"]})
    assert store.get_settings()["langs"] == ["en", "de"]


def test_set_settings_ui_lang_validation():
    store, _ = mk_store()
    try:
        store.set_settings({"ui_lang": "eng"})
        assert False
    except ValueError:
        pass
    store.set_settings({"ui_lang": "fr"})
    assert store.get_settings()["ui_lang"] == "fr"


def test_set_settings_bool_validation():
    store, _ = mk_store()
    try:
        store.set_settings({"onion_enabled": "yes"})
        assert False
    except ValueError:
        pass
    try:
        store.set_settings({"learning": 1})
        assert False
    except ValueError:
        pass
    store.set_settings({"onion_enabled": True, "learning": False})
    s = store.get_settings()
    assert s["onion_enabled"] is True
    assert s["learning"] is False


def test_thread_safety():
    store, _ = mk_store()
    p = store.create_playlist("ThreadTest")
    errors = []

    def add_videos(start):
        try:
            for i in range(100):
                store.add_to_playlist(p["id"], mk_video(id=f"t{start}{i}"))
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=add_videos, args=(i,)) for i in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    pl = next(x for x in store.list_playlists() if x["id"] == p["id"])
    assert len(pl["items"]) == 500  # capped


def test_atomic_writes():
    store, d = mk_store()
    p = store.create_playlist("Atomic")
    # Simulate crash during write by checking tmp files don't persist
    store.add_to_playlist(p["id"], mk_video(id="crash_test"))
    tmp_files = list(Path(d).glob("*.tmp"))
    assert len(tmp_files) == 0


def test_persist_across_instances():
    with tempfile.TemporaryDirectory() as d:
        store1 = S.Store(d)
        p = store1.create_playlist("Persist")
        store1.add_to_playlist(p["id"], mk_video(id="persist1"))
        store1.add_history(mk_video(id="hist1"))
        store1.subscribe("UC123", "Sub1")
        store1.set_settings({"langs": ["en", "de"]})

        store2 = S.Store(d)
        pls = store2.list_playlists()
        found = next(x for x in pls if x["id"] == p["id"])
        assert len(found["items"]) == 1
        assert found["items"][0]["id"] == "persist1"
        assert store2.history()[0]["id"] == "hist1"
        assert store2.subs() == [{"channel_id": "UC123", "name": "Sub1"}]
        assert store2.get_settings()["langs"] == ["en", "de"]


if __name__ == "__main__":
    import traceback
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            res[name[5:]] = ["PASS", ""]
        except Exception:
            rc = 1
            res[name[5:]] = ["FAIL", traceback.format_exc()[-600:]]
    import json
    print(json.dumps(res))
    sys.exit(rc)