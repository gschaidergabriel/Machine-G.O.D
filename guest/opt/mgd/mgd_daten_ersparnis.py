#!/usr/bin/env python3
"""mgd-daten-ersparnis: average saving per calendar month from PV and from the battery (MODEL, not measured).
Hourly model (PVGIS year + assumed load 8000 kWh/a, PV 11165 kWh/a, Reserva 15 kWh usable), tariffs from the Verbund invoice 08/2026 + OeMAG monthly prices.
The result is precomputed into mgd_daten_ersparnis.json (instant, no network); `--neu PVGIS.json` rebuilds it.
Usage: mgd-daten ersparnis [--neu PVGIS.json]"""
import datetime as dt
import json
import os
import sys

HIER = os.path.dirname(os.path.abspath(__file__))
JSON_PFAD = os.path.join(HIER, "mgd_daten_ersparnis.json")
MON = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"]
PV_JAHR, LAST_JAHR = 11165.0, 8000.0
HEIZ = {1: .20, 2: .16, 3: .12, 4: .06, 5: .01, 6: 0, 7: 0, 8: 0, 9: .01, 10: .07, 11: .15, 12: .22}
OEMAG = {1: 8.842, 2: 8.457, 3: 5.720, 4: 6.772, 5: 6.772, 6: 6.772, 7: 6.146, 8: 8.997, 9: 10.168, 10: 14.874, 11: 14.874, 12: 12.0}
CAP = {1: 12.99, 2: 12.99, 3: 12.99, 4: 8.85, 5: 8.85, 6: 8.85, 7: 10.18, 8: 10.18, 9: 10.18, 10: 19.89, 11: 19.89, 12: 19.89}
VERT, NETZ, UST, SOZ_CT = 12.99, 5.17 + 0.658 + 0.1, 1.2, 6.0


def _form(hh, art):
    if art == "grund":
        return [.5, .4, .4, .4, .4, .6, 1., 1.3, 1., .8, .8, .9, 1., .9, .8, .8, 1., 1.4, 1.8, 1.8, 1.6, 1.3, 1., .7][hh]
    return [1.2, 1.2, 1.2, 1.2, 1.3, 1.4, 1.3, 1.1, 1., .9, .8, .8, .8, .8, .8, .9, 1., 1., 1., 1., 1., 1., 1.1, 1.1][hh]


def rechnen(pvgis_pfad):
    h = json.load(open(pvgis_pfad))["outputs"]["hourly"]
    t0 = [dt.datetime.strptime(r["time"], "%Y%m%d:%H%M") + dt.timedelta(hours=1) for r in h]
    praw = [r["P"] for r in h]
    pv = [p / sum(praw) * PV_JAHR for p in praw]
    mon = [t.month for t in t0]
    hour = [t.hour for t in t0]
    nd = {m: sum(1 for x in mon if x == m) / 24 for m in range(1, 13)}
    fg = sum(_form(x, "grund") for x in range(24))
    fw = sum(_form(x, "wp") for x in range(24))
    last = [3000 / 366 * _form(hour[i], "grund") / fg
            + (1000 / 366 + 4000 * HEIZ[mon[i]] / nd[mon[i]]) * _form(hour[i], "wp") / fw for i in range(len(h))]
    k = LAST_JAHR / sum(last)
    last = [x * k for x in last]

    def sim(pv_an, akku_kwh):
        soc, eta = 0.0, .95
        M = {m: dict(imp=0.0, exp=0.0, erl=0.0, last=0.0, ent=0.0) for m in range(1, 13)}
        for i in range(len(h)):
            m = mon[i]
            M[m]["last"] += last[i]
            ueber = (pv[i] if pv_an else 0.0) - last[i]
            if ueber >= 0:
                r = min(ueber, (akku_kwh - soc) / eta, 10.0)
                soc += r * eta
                ueber -= r
                M[m]["exp"] += ueber
                M[m]["erl"] += ueber * OEMAG[m] / 100
            else:
                b = -ueber
                r = min(b, soc * eta, 10.0)
                soc -= r / eta
                M[m]["ent"] += r
                M[m]["imp"] += b - r
        return M

    allow = {m: 2900 * nd[m] / 366 for m in range(1, 13)}

    def kosten(kwh, m, soz):          # brutto €, nur arbeitsabhängige Anteile (Fixkosten bleiben gleich)
        if soz:
            a = min(kwh, allow[m])
            c = a * SOZ_CT + (kwh - a) * min(VERT, CAP[m])
        else:
            c = kwh * VERT
        return (c + kwh * NETZ) * UST / 100

    ohne, nur_pv, mit_akku = sim(False, 0.0), sim(True, 0.0), sim(True, 15.0)
    out = {"monate": {}, "annahmen": (
        "MODELL (keine Messung): PVGIS-Jahr, PV 11.165 kWh/a, Haushalt 8.000 kWh/a (Heizung 4.000 nach Heizgradtagen angenommen), "
        "Akku Reserva 15 kWh nutzbar, ~90 % Rundlauf; Bezug Verbund 12,99 ct + Netz 5,93 ct, +20 % USt (brutto); "
        "Sozialtarif § 36 ElWG 6 ct für ~240 kWh/Monat anteilig; Einspeisung OeMAG-Monatspreise 2026 (Dez. geschätzt 12 ct), netto; "
        "Fixkosten (Grundpreis, Leistung, Messung) bleiben gleich und sind nicht enthalten.")}
    for soz in (True, False):
        key = "mit_sozialtarif" if soz else "ohne_sozialtarif"
        for m in range(1, 13):
            pv_eur = kosten(ohne[m]["imp"], m, soz) - kosten(nur_pv[m]["imp"], m, soz) + nur_pv[m]["erl"]
            ak_eur = kosten(nur_pv[m]["imp"], m, soz) - kosten(mit_akku[m]["imp"], m, soz) + mit_akku[m]["erl"] - nur_pv[m]["erl"]
            d = out["monate"].setdefault(str(m), {"monat": MON[m - 1], "pv_kwh_mod": round(sum(pv[i] for i in range(len(h)) if mon[i] == m)),
                                                   "last_kwh": round(ohne[m]["last"]),
                                                   "akku_kwh_entladen": round(mit_akku[m]["ent"])})
            d[key] = {"pv_eur": round(pv_eur, 2), "akku_eur": round(ak_eur, 2)}
    for key in ("mit_sozialtarif", "ohne_sozialtarif"):
        out["jahr_" + key] = {"pv_eur": round(sum(v[key]["pv_eur"] for v in out["monate"].values()), 2),
                              "akku_eur": round(sum(v[key]["akku_eur"] for v in out["monate"].values()), 2)}
    return out


def text(d):
    L = ["Durchschnittliche Ersparnis pro Kalendermonat (MODELL, Jahresmittel je Monat; € brutto):",
         "Monat  PV-Ersparnis(mit Soz.)  Akku-Ersparnis(mit Soz.)  PV(ohne Soz.)  Akku(ohne Soz.)"]
    for m in range(1, 13):
        v = d["monate"][str(m)]
        L.append(f"{v['monat']:<5}  {v['mit_sozialtarif']['pv_eur']:>12.2f}  {v['mit_sozialtarif']['akku_eur']:>20.2f}  "
                 f"{v['ohne_sozialtarif']['pv_eur']:>14.2f}  {v['ohne_sozialtarif']['akku_eur']:>14.2f}")
    for key, name in (("mit_sozialtarif", "mit Sozialtarif"), ("ohne_sozialtarif", "ohne Sozialtarif")):
        j = d["jahr_" + key]
        L.append(f"Jahr {name}: PV {j['pv_eur']:.0f} € (Ø {j['pv_eur'] / 12:.0f} €/Monat), Akku {j['akku_eur']:.0f} € (Ø {j['akku_eur'] / 12:.0f} €/Monat)")
    L.append("PV-Ersparnis = vermiedener Zukauf + OeMAG-Erlös (Vergleich: ohne PV). Akku-Ersparnis = zusätzlicher Nutzen des Akkus gegenüber PV allein (Vergleich: PV ohne Akku).")
    L.append(d["annahmen"])
    L.append("Gemessen liegen erst wenige Tage vor (PV-Tagebuch seit 11.12.2026): `mgd-daten pv`.")
    return "\n".join(L)


def main(argv):
    if argv[:1] == ["--neu"] and len(argv) == 2:
        d = rechnen(argv[1])
        json.dump(d, open(JSON_PFAD, "w"), ensure_ascii=False, indent=1)
        print(text(d))
        return 0
    try:
        print(text(json.load(open(JSON_PFAD))))
    except OSError as e:
        print(f"Ersparnis-Tabelle nicht lesbar: {type(e).__name__}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
