#!/usr/bin/env python3
"""Acceptance checks for mgd_zeitraffer.py (no camera, no network): Dach-Filter, Zeitplan, Segmente, Sperrschutz bei 401, Geheimnisse maskiert,
Dramaturgie ohne Personennamen, Ablage der Host-Bruecke nie ueberschreibend. Prints JSON name -> [PASS|FAIL, detail]."""
import json, os, sys, tempfile, traceback, types
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), "..", "sync"))
import mgd_zeitraffer as Z


def test_glaetten_entfernt_ausreisser():
    assert Z.glaetten(["dach"] * 4 + ["nicht"] + ["dach"] * 4) == ["dach"] * 9
    assert Z.glaetten(["nicht"] * 5 + ["dach"] + ["nicht"] * 5) == ["nicht"] * 11


def test_dachfilter_mit_refs():
    refs = json.load(open(Z.REFS))
    assert len(refs["dach"]) >= 10 and len(refs["nicht"]) >= 3
    assert Z.klassifiziere_sig(refs["dach"][3], refs)[0] == "dach"
    assert Z.klassifiziere_sig(refs["nicht"][0], refs)[0] == "nicht"
    fremd = [(-1.7 if i % 2 else 1.7) for i in range(576)]          # Schachbrett: gleicht keinem Referenzbild -> nicht
    assert Z.klassifiziere_sig(fremd, refs)[0] == "nicht"


def test_zeitplan_summe_und_tempo():
    mot = [0.0] * 50 + [1.0] * 50
    c = Z.zeitplan(mot, 40)
    assert abs(sum(c) - 40 * Z.FPS) <= 1
    assert sum(c[50:]) > 2.5 * sum(c[:50])                               # Aktion langsamer (mehr Ausgabebilder), Ruhe schneller
    assert min(c) >= 0


def test_segmente_kurzes_tor_wird_weggelassen():
    d = tempfile.mkdtemp()
    old = Z.ARBEIT
    Z.ARBEIT = d
    try:
        os.makedirs(os.path.join(d, "t", "tor"))
        namen = ["%06d" % (90000 + i * 30) for i in range(10)]
        for n in namen:
            open(os.path.join(d, "t", "tor", n + ".jpg"), "w").close()
        tor = {n: ("dach" if n in namen[4:6] else "nicht") for n in namen}
        seg = Z.segmente(namen, [3] * 10, tor, "t")                      # Tor nur 6 Bilder = 0,25 s -> weg
        assert len(seg) == 1 and seg[0][0] is False
        tor = {n: "dach" for n in namen}
        assert Z.segmente(namen, [12] * 10, tor, "t")[0][0] is True
    finally:
        Z.ARBEIT = old


def test_401_setzt_sperre_und_bricht_ab():
    d = tempfile.mkdtemp()
    old = (Z.ARBEIT, Z.SPERRE, Z.subprocess.run)
    Z.ARBEIT, Z.SPERRE = d, os.path.join(d, "SPERRE")
    calls = []
    def fake(*a, **k):
        calls.append(a)
        return types.SimpleNamespace(returncode=1, stderr="method DESCRIBE failed: 401 Unauthorized", stdout="")
    Z.subprocess.run = fake
    try:
        try:
            Z.holt_bild("rtsp://u:p@10.0.2.101:554", Z.dt.datetime(2026, 12, 10, 9, 0), os.path.join(d, "x.jpg"))
            raise AssertionError("kein Abbruch")
        except Z.Abbruch:
            pass
        assert os.path.exists(Z.SPERRE) and len(calls) == 1               # genau EIN Versuch
        try:
            Z.abtasten("garten", "2026-12-10", "09:00", "09:01", 30)
            raise AssertionError("lief trotz Sperre")
        except Z.Abbruch as e:
            assert "Sperrdatei" in str(e)
    finally:
        Z.ARBEIT, Z.SPERRE, Z.subprocess.run = old


def test_maske_und_basis_ohne_pfad():
    assert "geheim" not in Z.maske("Error opening rtsp://admin:geheim@10.0.2.101:554/cam/x failed")
    d = tempfile.mkdtemp()
    f = os.path.join(d, "k.json")
    json.dump({"kamera-31": "rtsp://admin:pw@10.0.2.101:554/cam/realmonitor?channel=1"}, open(f, "w"))
    old = Z.ZUGANG
    Z.ZUGANG = f
    try:
        b = Z.zugang_basis("kamera-31")
        assert b == "rtsp://admin:pw@10.0.2.101:554" and "realmonitor" not in b
    finally:
        Z.ZUGANG = old


def test_quelltext_regeln():
    src = open(os.path.join(HERE, "mgd_zeitraffer.py"), encoding="utf-8").read()
    assert "AbsoluteMove" not in src and "ContinuousMove" not in src and "-f\", \"rtsp" not in src
    names = ["Gabriel", "Andreas", "Philipp", "Jassem"]
    namen = ["%06d" % (73000 + i * 30) for i in range(300)]
    txt = json.dumps(Z.beats(namen, [0.3] * 300, {n: "dach" for n in namen}, True), ensure_ascii=False)
    assert not any(n in txt for n in names)
    assert "GAT" in txt or "G-A-T" in txt


def test_bruecke_ablage_nie_ueberschreiben():
    try:
        import mgd_files_srv as S
    except ImportError:
        return                                                           # nur am Host pruefbar (Bruecke liegt in sync/)
    d = tempfile.mkdtemp()
    S.ZR_OUT = S.Path(d)
    import base64
    mp4 = base64.b64encode(b"\0\0\0\x18ftypisom" + b"x" * 50).decode()
    a = S.zr_ablage("v.mp4", mp4)
    b = S.zr_ablage("v.mp4", mp4)
    assert a["path"] != b["path"] and os.path.exists(a["path"]) and b["path"].endswith("v_2.mp4")
    assert S.zr_ablage("../x.mp4", mp4)["path"].startswith(d)          # Pfadanteile werden abgeschnitten, nie ausserhalb
    for bad in ("x.sh", ".mp4"):
        try:
            S.zr_ablage(bad, mp4)
            raise AssertionError(bad)
        except S.Fail:
            pass


if __name__ == "__main__":
    res = {}
    for n, f in sorted(globals().items()):
        if n.startswith("test_"):
            try:
                f()
                res[n[5:]] = ["PASS", ""]
            except Exception as e:
                res[n[5:]] = ["FAIL", "".join(traceback.format_exception_only(type(e), e)).strip()[:300]]
    print(json.dumps(res, indent=1))
    sys.exit(0 if all(v[0] == "PASS" for v in res.values()) else 1)
