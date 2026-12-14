"""Real App wiring (no fakes): handlers must receive the modules/classes they call."""
import tempfile
from pathlib import Path

import mgd_tube as T
import mgd_tube_get as G


def test_real_app_recs_and_rec_module():
    with tempfile.TemporaryDirectory() as d:
        app = T.App(Path(d), "/bin/false", "/bin/false")
        assert hasattr(app.rec, "recommend") and hasattr(app.rec, "load_profile")
        h = G.GetHandler(app.store, app.sources, app.rec, app.ranker, app.media, app.vlc)
        status, _, body = h._recs({"n": ["3"]})
        assert status == 200 and "items" in body
