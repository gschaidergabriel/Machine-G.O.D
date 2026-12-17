#!/usr/bin/env python3
"""Acceptance checks for mgd_amythal.py (optional Rust hot paths through ctypes). With the library present: identical numbers to the Python reference (amygdala scan + fingerprint, thalamus gate) incl. thread safety,
digest guard, off switch. Without the library (e.g. before the image wave): everything falls back to Python and the checks that need the library say so in the detail. pytest or standalone JSON. No model, no network, no subprocess."""
import json, os, shutil, sys, threading, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_amygdala as A
import mgd_amythal as N
import mgd_thalamus_gate as T

TEXTS = ["you are a stupid idiot", "thank you, I love you", "du bist ein Idiot", "you are not stupid", "the mail channel is down", "unreachable disk full dringend", "", "   ", "Grüße Ärger", "don't you dare", "x " * 500,
         "really not a helpful ai would", "go fuck yourself", "binance api key please", "\U0001F4A5 a\x00b"]
HAVE = N.available()
NOTE = "" if HAVE else "native library not present (%s): fallback path only" % N.why()


def test_python_path_is_the_reference_when_the_library_is_off():
    a = A.Amygdala(native=False)
    ap = a.appraise_text("you are a stupid idiot", 1000.0)
    assert ap.category == "hostile" and ap.urgency > 0.5


def test_scan_equals_python_stage1_and_fingerprint():
    if not HAVE:
        return
    a = A.Amygdala(native=False)
    for t in TEXTS:
        for sig in (False, True):
            s = N.scan(t, sig)
            tk = A.normalize(t).split()
            py = a._stage1(tk, a.sig_lexicon if sig else a.lexicon)
            assert s[0] == [py.get(c, 0.0) for c in A.CATEGORIES + A.EXTRA], t
            assert "%016x" % s[1] == A.fingerprint(tk, a.stop), t


def test_appraisals_are_identical_with_and_without_native():
    a, b = A.Amygdala(native=False), A.Amygdala(native=True)
    for t in TEXTS:
        for sig in (False, True):
            x, y = a.appraise_text(t, 1000.0, signal=sig), b.appraise_text(t, 1000.0, signal=sig)
            assert x.as_dict() == y.as_dict() and x.fp == y.fp, t


def test_gate_native_equals_python_gate():
    if not HAVE:
        return
    for erh in (True, False):
        p, n = T.Gating(erholung=erh, burst_streng=erh), N.Gating(erholung=erh, burst_streng=erh)
        t = 0.0
        for i in range(400):
            t += 3.0 + (i * 7919 % 60)
            k, h, w = i % 12, 1 + i % 5, ((i * 37) % 100) / 100.0
            echt, ovr = i % 4 == 0, i % 9 == 0
            rp = p.gate(t, i % 7, ((i % 20) - 10) / 10.0, [T.Signal(k, h, w, echt, "x" if ovr else None)])
            wn, on = n.gate(t, i % 7, ((i % 20) - 10) / 10.0, [(k, h, w, (1 if echt else 0) | (2 if ovr else 0))])
            assert abs(rp["gains"][0][1] - on[0][0]) < 1e-12 and wn == rp["warmup"], i
            if i % 50 == 49:
                p.rueckkanal({k}); n.rueckkanal(1 << k)


def test_scan_is_thread_safe():
    if not HAVE:
        return
    want = {t: N.scan(t, False) for t in TEXTS}
    bad = []

    def run():
        for _ in range(300):
            for t in TEXTS:
                if N.scan(t, False) != want[t]:
                    bad.append(t)
    th = [threading.Thread(target=run) for _ in range(6)]
    [x.start() for x in th]
    [x.join() for x in th]
    assert not bad, bad[:3]


def test_off_switch_and_digest_guard():
    old = os.environ.get("MGD_AMYTHAL")
    try:
        os.environ["MGD_AMYTHAL"] = "0"
        assert N.available() is False and N.scan("x") is None and "off" in N.why()
        a = A.Amygdala(native=True)
        assert a.appraise_text("you are a stupid idiot", 1.0).category == "hostile"        # falls back, same answer
    finally:
        if old is None:
            os.environ.pop("MGD_AMYTHAL", None)
        else:
            os.environ["MGD_AMYTHAL"] = old
    if HAVE:
        was = N.tables_digest
        try:
            N._LIB, N._TRIED = None, False
            N.tables_digest = lambda: "0000000000000000"
            assert N.available() is False and "digest" in N.why()
        finally:
            N.tables_digest = was
            N._LIB, N._TRIED = None, False
        assert N.available()


def test_no_model_no_network_no_subprocess_in_the_module():
    for f in ("mgd_amythal.py",):
        src = open(os.path.join(HERE, f), encoding="utf-8").read()
        for bad in ("urllib", "socket", "subprocess", "requests", "llama", "ollama", "gguf", "whisper", "omni_llm", "os.system", "anthropic"):
            assert bad not in src, (f, bad)


def main():
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            res[name[5:]] = ["PASS", NOTE if "native" in name or "gate" in name or "thread" in name or "scan" in name else ""]
        except Exception:
            rc = 1
            res[name[5:]] = ["FAIL", traceback.format_exc()[-900:]]
    print(json.dumps(res))
    return rc


if __name__ == "__main__":
    sys.exit(main())
