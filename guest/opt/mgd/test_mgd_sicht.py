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


def test_route_wo():
    assert S.route("Wo ist Philipp?") == ("wo", "Wo ist Philipp?")
    assert S.route("wo sind die Ziegen gerade")[0] == "wo"
    assert S.route("Wer ist im Garten?")[0] == "wo"
    assert S.route("Was ist auf dem Grundstück?")[0] == "wo"
    assert S.route("wer oder was ist da")[0] == "wo"
    assert S.route("/wo Andreas") == ("wo", "Andreas")
    assert S.route("Ist alles ok auf dem Grundstück?")[0] == "lage"          # unchanged
    assert S.route("wo ist der Unterschied zwischen Python und Rust eigentlich") is None   # long chat stays with MG
    assert S.route("wer war Napoleon") is None
    assert S.route("was ist das hier für ein Fehler") is None


def test_wo_specific_goes_to_frage_whole_property_to_lage(tmp_path):
    calls = []
    def runner(name, *a, timeout=60):
        calls.append((name, a))
        return 0, "Philipp: Werkstatt 0.62, Haus 0.21"
    out = []
    s = S.Sicht(tmp_path, lambda c, t: out.append(t), lambda *a: None, runner)
    s.handle(1, *S.route("Wo ist Philipp?"))
    s.handle(1, *S.route("Was ist auf dem Grundstück?"))
    s.handle(1, *S.route("Wer ist im Garten?"))
    assert calls == [("kamerad-frage", ("Wo ist Philipp?",)), ("kamerad-lage", ()), ("kamerad-frage", ("Wer ist im Garten?",))]
    assert out[0] == "Philipp: Werkstatt 0.62, Haus 0.21"


def test_wo_missing_helper_and_error_are_honest(tmp_path):
    s, out, _ = mk(tmp_path)                                  # runner -> (-1, "") = helper missing
    s.handle(1, "wo", "Wo ist Philipp?")
    assert "kamerad-frage fehlt" in out[-1]
    s, out, _ = mk(tmp_path, {"kamerad-frage": (1, "")})
    s.handle(1, "wo", "Wo ist Philipp?")
    assert "rc 1" in out[-1]
