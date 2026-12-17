import importlib.util, os, subprocess as sp, sys
s = importlib.util.spec_from_file_location("rs", os.path.expanduser("~/mgd-sprache-wt/guest/opt/mgd/voice/run_server.py")); m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
fake = lambda out: (lambda *a, **k: sp.CompletedProcess(a, 0, out, ""))
f = 0
def t(n, ok):
    global f; print("PASS" if ok else "FAIL", n); f += 0 if ok else 1
t("sight question matched", all(m.SIGHT_Q.search(q) for q in ["Was siehst du?", "siehst du mich", "Beschreibe was du siehst", "what do you see"]))
t("other questions not matched", not any(m.SIGHT_Q.search(q) for q in ["Was bist du?", "Wie geht's", "17 mal 23"]))
t("fact carries retina text", "Person vor der Kamera" in m.sight_fact("Was siehst du?", run=fake("Camera: Person vor der Kamera")))
t("empty retina is said honestly", "nichts" in m.sight_fact("Was siehst du?", run=fake("")))
t("no fact for other text", m.sight_fact("Hallo", run=fake("x")) == "")
t("prompt contains the fact", "Person vor der Kamera" in (m.sight_fact("Was siehst du?", run=fake("Camera: Person vor der Kamera"))))
print("VOICE-SIGHT-PASS" if not f else "VOICE-SIGHT-FAIL"); sys.exit(bool(f))
