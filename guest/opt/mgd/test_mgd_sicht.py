import mgd_sicht as S

def mk(tmp_path, rc_out=None):
    out, ph = [], []
    def runner(name, *a, timeout=60):
        return (rc_out or {}).get(name, (-1, ""))
    return S.Sicht(tmp_path, lambda c, t: out.append(t), lambda c, p, cap: ph.append((p, cap)), runner), out, ph

def test_route():
    assert S.route("Ist alles ok auf dem Grundstück?")[0] == "lage"
    assert S.route("öffne beide Tore") == ("tor", ("oeffnen", "beide"))
    assert S.route("schließ das linke Tor")[1] == ("schliessen", "links")
    assert S.route("Bilder an") == ("schalter", ("bilder", "an"))
    assert S.route("schick mir einen Screenshot")[0] == "schirm"
    assert S.route("Foto vom Tor mit Gesicht")[0] == "bild"
    assert S.route("wie wird das Wetter") is None
