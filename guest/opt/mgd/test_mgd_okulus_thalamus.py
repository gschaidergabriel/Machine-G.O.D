#!/usr/bin/env python3
"""Checks for mgd_okulus_thalamus.py: the thalamus of Okulus as the host original has it (smallH GainCtl GC1 + hash encoder, constants of ~/okulus/okulus_vorstufe.py), stdlib only.
Equality with the host original is checked when it is present (skipped otherwise); the golden digest below was taken from that equality run, so a drift of any constant shows up on a machine without the host files, too.
pytest or standalone (prints {check: [PASS|FAIL, detail]} JSON)."""
import hashlib, json, os, random, sys, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_okulus as O
import mgd_okulus_thalamus as TH

HOST = os.path.expanduser("~/okulus")
WORDS = "terminal build pytest output editor panel status bar clock battery wifi invoice email contract legal browser video call spreadsheet".split()


def script():
    """a fixed scripted run: 80 steps of scenes (some bursts) and hearing numbers"""
    random.seed(5)
    t, out = 1000.0, []
    for i in range(80):
        t += random.choice([20, 30, 30, 60, 200])
        k = random.choice([0, 0, 0, 1, 6])
        sc = " ".join(random.sample(WORDS, 12)) if k == 6 else " ".join(WORDS[:12]) + " x%d" % (i % k if k else 0)
        g = {"zahlen": {"abw": random.random() * (8 if i % 17 == 0 else 1), "db": -50, "n30": random.randint(0, 3)}} if i % 2 else None
        out.append((t, {"text": sc}, g))
    return out


def run(fn):
    z, res = None, []
    for t, r, g in script():
        z, b = fn(z, r, g, t)
        res.append(None if b is None else (b["bedeutsam"], b["burst"], b["lernt"], sorted((k, v["relay"], v["burst"], v["z"]) for k, v in b["kanaele"].items() if k != "kamera_neu")))
    return res


def test_encoder_is_the_smallh_hash_encoder():
    v = TH.encode("Kamera Zufahrt: Person nah")
    assert len(v) == 384 and abs(sum(x * x for x in v) - 1.0) < 1e-9
    assert TH.encode("") == [0.0] * 384                                                    # no features, no norm: the zero vector, as the original
    assert TH.encode("abc abc") == TH.encode("abc abc") and TH.encode("abc def") != TH.encode("def abc")      # bigrams: order counts


def test_gain_ctl_gc1_habituates_and_bursts_dishabituate():
    c, s = TH.CFG["sicht_neu"], TH.State()
    s, _ = TH.step(c, s, 0.2, 0.0)                                                          # first sample initialises the baseline and relays
    relays = 0
    for _ in range(30):
        s, o = TH.step(c, s, 0.2, 30.0)
        relays += o["relay"]
    assert relays == 0 and s.adapt == 0.0                                                   # steady = nothing relayed
    s, o = TH.step(c, s, 1.0, 30.0)
    assert o["burst"] and o["relay"] and s.adapt == 0.0 and s.bursts == 1                   # a jump of 0.8 over a floor of 0.04 is far beyond z 6


def test_constants_are_the_host_originals():
    assert (TH.CFG["sicht_neu"].relay_z, TH.CFG["sicht_neu"].burst_z, TH.CFG["sicht_neu"].mad_floor, TH.CFG["sicht_neu"].tau_baseline) == (3.0, 6.0, 0.04, 900.0)
    assert (TH.CFG["hoer_abw"].mad_floor, TH.CFG["hoer_n30"].mad_floor, TH.CFG["hoer_n30"].tau_baseline) == (0.6, 1.5, 1800.0)
    assert TH.DIM == 384 and TH.TAU_EMA_S == 90.0


def test_golden_digest_of_a_scripted_run():
    d = hashlib.sha1(json.dumps(run(lambda z, r, g, t: TH.schritt(z, r, g, t, normal=O.normal)), sort_keys=True).encode()).hexdigest()[:16]
    assert d == GOLDEN, d


def test_equals_the_host_original_when_present():
    if not os.path.exists(os.path.join(HOST, "okulus_vorstufe.py")):
        return
    try:
        import numpy                                                                        # noqa: F401
    except ImportError:
        return
    sys.path.insert(0, HOST)
    import okulus_vorstufe as HV, okulus_eingang as EI
    assert run(lambda z, r, g, t: HV.schritt(z, r, g, t, normal=EI.normal)) == run(lambda z, r, g, t: TH.schritt(z, r, g, t, normal=O.normal))


def test_old_approximation_state_and_vector_size_do_not_break_it():
    old = {"ts": 900.0, "ema": [0.1] * 128, "kan": {"sicht_neu": {"mean": 0.3, "var": 0.01, "n": 7}}}      # what the earlier stdlib approximation stored
    z, b = TH.schritt(old, {"text": "terminal one two three"}, None, 1000.0, normal=O.normal)
    assert b is None and len(z["ema"]) == 384                                               # one step to build the new-size average (as the original's first step), no crash
    z, b = TH.schritt(z, {"text": "terminal one two three"}, None, 1030.0, normal=O.normal)
    assert b is not None and "mean" not in z["kan"]["sicht_neu"], (b, z["kan"]["sicht_neu"])


def test_camera_channel_is_its_own_and_coupling_is_the_hard_number():
    z, b = TH.schritt(None, {"text": "Schirm 1 terminal\nKamera tor: leer"}, None, 100.0, normal=O.normal, kamera_text="Kamera tor: leer")
    assert b is None                                                                        # the very first step only builds the averages
    z, b = TH.schritt(z, {"text": "Schirm 1 terminal\nKamera tor: leer"}, None, 115.0, normal=O.normal, kamera_text="Kamera tor: leer")
    assert {"sicht_neu", "kamera_neu"} <= set(b["kanaele"]) and b["kopplung"]["art"] == "nur_sicht_da"
    z, b = TH.schritt(z, {"text": "Schirm 1 terminal\nKamera tor: leer"}, {"zahlen": {"abw": 9.0, "n30": 4}}, 145.0, normal=O.normal, kamera_text="Kamera tor: leer")
    assert b["kopplung"]["art"] in ("nur_gehoer_abweichend", "beide_ueblich", "beide_abweichend"), b["kopplung"]


GOLDEN = "cc0c7da49f84bd53"


def main():
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            res[name[5:]] = ["PASS", ""]
        except Exception:
            rc = 1
            res[name[5:]] = ["FAIL", traceback.format_exc()[-600:]]
    print(json.dumps(res))
    return rc


if __name__ == "__main__":
    sys.exit(main())
