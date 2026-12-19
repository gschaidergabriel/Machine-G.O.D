from test_mgd_sicht import mk

def test_bild_needs_switch_and_deletes(tmp_path):
    jpg = tmp_path / "x.jpg"; jpg.write_bytes(b"x")
    s, out, ph = mk(tmp_path, {"mgd-sicht-bild": (0, str(jpg))})
    s.handle(1, "bild", ("tor", False)); assert not ph and "Bilder an" in out[-1]
    s.handle(1, "schalter", ("bilder", "an")); s.handle(1, "bild", ("tor", False))
    assert ph and ph[0][0] == str(jpg) and not jpg.exists()

def test_tor_unconfigured_and_log(tmp_path):
    s, out, _ = mk(tmp_path)
    s.handle(1, "tor", ("oeffnen", None)); assert "Welches Tor" in out[-1]
    s.handle(1, "tor", ("oeffnen", "beide")); assert "nicht eingerichtet" in out[-1]
    assert "oeffnen beide" in (tmp_path / "tor.log").read_text()

def test_lage_and_missing(tmp_path):
    s, out, _ = mk(tmp_path, {"kamerad-lage": (0, "alles ruhig")})
    s.handle(1, "lage", None); assert "alles ruhig" in out[-1]
    s.handle(1, "schirm", None); assert "Bilder an" in out[-1]
