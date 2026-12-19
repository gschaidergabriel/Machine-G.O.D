#!/usr/bin/env python3
"""Tests fuer mgd_daten_strom: Rechenkerne gegen die Referenzwerte (Claude 19.12.2026, Toleranz +-5 %) und Aktualitaetstest (Kopie der Zaehlerdatei mit Testtag).
Aufruf: python3 test_mgd_daten_strom.py   (oder pytest). Exit 0 = alles gruen. Liest Quellen live (Cache erlaubt: MGD_STROM_OFFLINE=1)."""
import csv
import datetime as dt
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_daten_strom as S


def nah(ist, soll, tol=0.05, name=""):
    assert abs(ist - soll) <= abs(soll) * tol, "%s: %.3f weicht von Referenz %.3f um mehr als %.0f %% ab" % (name, ist, soll, tol * 100)


def test_verbund_rechnung():
    v = S.verbund()
    assert "fehler" not in v, v
    nah(v["arbeitspreis"] * 100, 12.99, .001, "Arbeitspreis ct")
    nah(v["grundpreis"], 2.99, .001, "Grundpreis")
    nah(v["netznutzung"] * 100, 5.17, .001, "Netznutzung ct")
    nah(v["netzverlust"] * 100, 0.658, .001, "Netzverlust ct")
    nah(v["leistungspreis"], 4.50, .001, "Leistungspreis")
    nah(v["messung"], 2.10, .001, "Messung")
    nah(v["energieabgabe"] * 100, 0.1, .001, "Energieabgabe ct")
    nah(v["kontingent_jahr_kwh"], 2900, .005, "Kontingent")
    nah(v["sozial_unterer_ct"], 6.0, .001, "unterer Referenzwert")
    nah(v["sozial_oberer_ct"], 8.85, .001, "oberer Referenzwert Q2")


def test_bezugspreise():
    v = S.verbund()
    bp = S.bezug_preise(v)
    nah(bp["normal"], 22.70, .01, "normal brutto")
    nah(bp["sozial"], 14.31, .01, "sozial brutto")


def test_jahreskosten():
    v = S.verbund()
    nah(S.kosten_jahr(v, 2815, True, 8.85), 498, .05, "mit PV+Sozialtarif Bezug")
    nah(S.kosten_jahr(v, 8000, False, 0), 1950, .05, "ohne PV ohne Sozialtarif")
    lo, hi = S.kosten_jahr(v, 8000, True, 8.85), S.kosten_jahr(v, 8000, True, 12.99)
    assert 1450 * .95 <= lo <= hi <= 1700 * 1.05, (lo, hi)


def test_gat_monate():
    g = S.gat()
    assert "fehler" not in g, g
    assert g["module"] == 21 and abs(g["kwp"] - 9.87) < .01 and abs(g["jahr_kwh"] - 11165) < 1
    ref = [380, 550, 1040, 1270, 1370, 1370, 1500, 1330, 1030, 710, 350, 280]
    assert g["monate"] and len(g["monate"]) == 12, g.get("monate_methode")
    for i, (a, b) in enumerate(zip(g["monate"], ref)):
        assert abs(a - b) <= 40, "GAT Monat %d: %s statt ca. %s" % (i + 1, a, b)
    assert abs(sum(g["monate"]) - g["jahr_kwh"]) < g["jahr_kwh"] * .02


def test_oemag_und_referenz():
    op = S.oemag_preise()
    assert "fehler" not in op, op
    for m, x in {1: 8.842, 2: 8.457, 3: 5.720, 4: 6.772, 7: 6.146, 8: 8.997, 9: 10.168, 10: 14.874}.items():
        assert abs(op["monate"][m] - x) < 1e-6, (m, op["monate"].get(m))
    r = S.referenzwerte()["werte"]
    assert abs(r["2026/Q2"] - 8.85) < .011 and abs(r["2026/Q3"] - 10.18) < .011 and abs(r["2026/Q4"] - 19.89) < .011, r


def _csv_kopie(extra=None):
    d = tempfile.mkdtemp()
    p = os.path.join(d, "tage-testkopie.csv")
    shutil.copy(S.CSV_STANDARD, p)
    if extra:
        open(p, "a").write(extra + "\n")
    return p


def test_ertrag_referenz_und_aktualitaet():
    p = _csv_kopie()
    rows = S.lade_csv(p)
    o, f = S.ertrag_vergleich(p)
    assert f is None, f
    erste, letzte = rows[0], rows[-1]
    assert abs(o["real_kwh"] - (letzte["pv_kwh"] - erste["pv_kwh"])) < 1e-6
    if o["von"] == "2026-12-11" and o["bis"] == "2026-12-19":        # Referenzstand 19.12.2026 (8 Tage)
        nah(o["real_kwh"], 49.6, .05, "real")
        nah(o["gat_roh_kwh"], 8 * 280 / 31, .12, "GAT roh (Monatswert 280, +-25 abgelesen)")
        assert .62 <= o["quote_22"] <= .76 and .64 <= o["quote_21"] <= .78, (o["quote_21"], o["quote_22"])
        assert 7200 <= o["jahr_22"] <= 8400, o["jahr_22"]
    # Aktualitaetstest: ein Testtag mehr in der KOPIE (Original bleibt unberuehrt) -> Zahlen muessen sich aendern
    orig_hash = open(S.CSV_STANDARD, "rb").read()
    neu = letzte["datum"] + dt.timedelta(days=1)
    p2 = _csv_kopie("%s,%.3f,%.3f,%.3f,%.3f,%.3f" % (neu.isoformat(), letzte["pv_kwh"] + 40.0, letzte["einspeisung_kwh"] + 1, letzte["netzbezug_kwh"] + 30, letzte["akku_geladen_kwh"] + 3, letzte["akku_entladen_kwh"] + 3))
    o2, f2 = S.ertrag_vergleich(p2)
    assert f2 is None, f2
    assert o2["tage"] == o["tage"] + 1 and abs(o2["real_kwh"] - o["real_kwh"] - 40.0) < 1e-6 and o2["bis"] == neu.isoformat()
    assert o2["quote_22"] > o["quote_22"] + .03, "Quote muss mit dem staerkeren Testtag steigen"
    assert open(S.CSV_STANDARD, "rb").read() == orig_hash, "Original darf nicht veraendert werden"


def test_spot_kern():
    v, op, g = S.verbund(), S.oemag_preise(), S.gat()
    r, f = S.spot_rechnen(v, op, g, verschleiss_ct=0.0)
    assert f is None, f
    nah(r["netzladung_eur_jahr"], 140, .6, "Netzladung 80-200")           # Referenzband 80-200 EUR
    assert 70 <= r["netzladung_eur_jahr"] <= 220
    assert 380 <= r["oemag_eur"] <= 500, r["oemag_eur"]                    # Referenz ca. 454
    assert 300 <= r["spot_nur_neg_eur"] <= 520
    assert 650 <= r["spot_verschoben_eur"] <= 860, r["spot_verschoben_eur"]
    r4, _ = S.spot_rechnen(v, op, g, verschleiss_ct=4.0)
    assert r4["netzladung_eur_jahr"] < r["netzladung_eur_jahr"]


def main():
    fehler = 0
    for n, f in sorted(globals().items()):
        if n.startswith("test_") and callable(f):
            try:
                f()
                print("PASS", n)
            except Exception as e:  # noqa: BLE001
                fehler += 1
                print("FAIL", n, type(e).__name__, e)
    print("test:%d" % (1 if fehler else 0), "%d Fehler" % fehler)
    return 1 if fehler else 0


if __name__ == "__main__":
    sys.exit(main())
