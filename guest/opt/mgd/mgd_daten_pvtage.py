#!/usr/bin/env python3
"""mgd-daten-pvtage: the MEASURED energy history from the PV diary (Fronius lifetime counters, one snapshot per day) as daily values.
Read-only, numbers only. The counters are lifetime totals, so a day = difference to the previous snapshot.
House consumption is calculated from the energy balance (PV + grid import + battery discharge - feed-in - battery charge), without conversion losses.
Usage: mgd-daten-pvtage [--tage N] [--csv PATH]"""
import csv
import os
import sys

DEFAULT_CSV = os.path.expanduser("~/.local/share/pv-tagebuch/tage.csv")
COLS = ("pv_kwh", "einspeisung_kwh", "netzbezug_kwh", "akku_geladen_kwh", "akku_entladen_kwh")


def load(path):
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            try:
                rows.append({"datum": r["datum"], **{c: float(r[c]) for c in COLS}})
            except (KeyError, TypeError, ValueError):
                continue
    return sorted(rows, key=lambda r: r["datum"])


def daily(rows):
    out = []
    for prev, cur in zip(rows, rows[1:]):
        d = {c: cur[c] - prev[c] for c in COLS}
        if any(v < -0.001 for v in d.values()):      # counter reset or replaced meter: skip, never invent
            continue
        d["datum"] = cur["datum"]
        d["haus_kwh"] = d["pv_kwh"] + d["netzbezug_kwh"] + d["akku_entladen_kwh"] - d["einspeisung_kwh"] - d["akku_geladen_kwh"]
        out.append(d)
    return out


def report(path, tage=14):
    rows = load(path)
    days = daily(rows)
    if not days:
        return "PV-Tagebuch: noch keine Tageswerte (weniger als zwei Zählerstände)."
    days = days[-tage:]
    n = len(days)
    lines = [f"PV-Tagebuch (gemessen, Fronius-Zähler, {n} Tage von {days[0]['datum']} bis {days[-1]['datum']}; Tageswert = Differenz der Zählerstände zum Vortag):",
             "Tag        PV   Einsp.  Netzbezug  Akku_laden  Akku_entl.  Haus(berechnet)  [kWh]"]
    for d in days:
        lines.append(f"{d['datum']}  {d['pv_kwh']:5.1f}  {d['einspeisung_kwh']:5.1f}   {d['netzbezug_kwh']:7.1f}    {d['akku_geladen_kwh']:6.1f}      {d['akku_entladen_kwh']:6.1f}      {d['haus_kwh']:7.1f}")
    avg = lambda k: sum(d[k] for d in days) / n
    lines.append(f"Mittel pro Tag: PV {avg('pv_kwh'):.1f}, Einspeisung {avg('einspeisung_kwh'):.1f}, Netzbezug {avg('netzbezug_kwh'):.1f}, Haus (berechnet) {avg('haus_kwh'):.1f} kWh.")
    lines.append(f"Hochrechnung nur als Größenordnung, die Messreihe ist kurz ({len(rows)} Zählerstände seit {rows[0]['datum']}, Winter): Haus x365 = {avg('haus_kwh') * 365:.0f} kWh/Jahr.")
    lines.append("Haus(berechnet) = PV + Netzbezug + Akku_entl. - Einspeisung - Akku_laden (ohne Wandlerverluste). Quelle: ~/.local/share/pv-tagebuch/tage.csv")
    return "\n".join(lines)


def main(argv):
    tage, path = 14, DEFAULT_CSV
    it = iter(argv)
    for a in it:
        if a == "--tage":
            tage = max(1, int(next(it, "14")))
        elif a == "--csv":
            path = next(it, path)
    try:
        print(report(path, tage))
    except OSError as e:
        print(f"PV-Tagebuch nicht lesbar: {type(e).__name__}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
