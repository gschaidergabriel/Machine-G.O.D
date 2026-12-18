#!/usr/bin/env python3
"""mgd_daten_selftest: canary for Machine God's real-data routes (data, files, web). Stdlib only.

Runs fixed cases against the REAL sources, writes ~/mgd/daten/selftest.json and exits 1 when a case fails.
`degraded_note()` turns the last result into one honest line for the Telegram context, so a silent failure
(the main way tool agents end up fabricating) is named instead of papered over.
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
OUT = os.path.expanduser(os.environ.get("MGD_SELFTEST_JSON", "~/mgd/daten/selftest.json"))
MAX_AGE_S = 3 * 3600


def case(name, fn, results):
    t = time.monotonic()
    try:
        ok, detail = fn()
    except Exception as error:   # noqa: BLE001
        ok, detail = False, type(error).__name__ + ": " + str(error)[:120]
    results[name] = {"ok": bool(ok), "ms": int((time.monotonic() - t) * 1000), "detail": str(detail)[:200]}


def run():
    import mgd_tg_kontext as K
    import mgd_webbroker as W
    kx = K.default_kontext()
    res = {}
    case("pv-live", lambda: (lambda b: ("MPPT" in b or " W" in b, b[:80].replace("\n", " ")))(kx.data_fn("wie viel Leistung macht die PV gerade")), res)
    case("verbrauch", lambda: (lambda b: ("Haus (berechnet)" in b, "ok" if "Haus (berechnet)" in b else b[:80]))(kx.data_fn("wie sieht mein verbrauchsmuster aus")), res)

    def files():
        from mgd_daten_index import Index
        db = os.environ.get("MGD_DATEN_DB") or os.path.expanduser("~/.local/share/mgd-daten/index.db")
        i = Index(db, [os.path.expanduser("~/ANDREAS_PC")])
        n = i.status()["files"]
        hit = i.search("Marktpreisvertrag OeMAG", 1)
        return n >= 20000 and bool(hit), "%d files, hit=%s" % (n, bool(hit))
    case("dateien", files, res)

    def web():
        r = W.omnipool_search("Photovoltaik Förderung Österreich", 3)
        return bool(r), "%d results, first=%s" % (len(r), (r[0]["url"] if r else "-")[:60])
    case("websuche", web, res)
    case("weblesen", lambda: (lambda t: (len(t) > 200, "%d chars" % len(t)))(W.omnipool_read("https://www.oem-ag.at/marktpreis", 800)), res)
    doc = {"ts": int(time.time()), "ok": all(v["ok"] for v in res.values()), "cases": res}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    tmp = OUT + ".tmp"
    with open(tmp, "w") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    os.replace(tmp, OUT)
    return doc


def degraded_note(path=None, now=None):
    """'' when healthy/unknown/stale; else one line naming the failing sources."""
    try:
        doc = json.load(open(path or OUT))
    except (OSError, ValueError):
        return ""
    if (now or time.time()) - doc.get("ts", 0) > MAX_AGE_S or doc.get("ok"):
        return ""
    bad = ", ".join(k for k, v in doc["cases"].items() if not v["ok"])
    return "[Selbsttest %s: zuletzt gestört: %s — das ehrlich sagen, nicht raten.]" % (time.strftime("%H:%M", time.localtime(doc["ts"])), bad)


if __name__ == "__main__":
    d = run()
    for k, v in d["cases"].items():
        print("%-10s %-4s %5d ms  %s" % (k, "OK" if v["ok"] else "FAIL", v["ms"], v["detail"]))
    print("SELFTEST_OK" if d["ok"] else "SELFTEST_FAIL")
    sys.exit(0 if d["ok"] else 1)
