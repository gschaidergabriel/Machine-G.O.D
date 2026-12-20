#!/usr/bin/env python3
"""mgd-daten-strom: Strom-/PV-Analysen aus den ORIGINALQUELLEN, jedes Mal frisch (nichts auswendig, nichts hartkodiert, was sich lesen laesst).
Laeuft auf dem HOST (Dokumente, Zaehlerdatei, Internet); der Gast ruft es ueber die Bruecke (mgd-strom-call).
Nur lesend: kein Modbus, keine Akku-/Wechselrichter-Befehle, keine Vertrags- oder Tarifaktion, nichts wird gesendet.

  mgd-daten strom vertraege          Verbund-Rechnung, OeMAG-Vertrag + Marktpreise, E-Control-Referenzwerte, GAT/PV*SOL, Rechnung, Foerdervertrag
  mgd-daten strom tarif              Preise brutto je kWh (Bezug/Einspeisung), Sozialtarif-Regel, Jahreskosten ohne/mit PV
  mgd-daten strom ertrag-vergleich   echter PV-Ertrag (Zaehlerdatei) gegen GAT-Prognose, wetterkorrigiert, Jahreshochrechnung
  mgd-daten strom spot               Spot (EPEX/aWATTar) + KI-Netzladung/Einspeisung gegen Verbund + OeMAG
  mgd-daten strom ersparnis [--tag heute|gestern|JJJJ-MM-TT]   Ersparnis eines Tages durch PV und Akku aus den gemessenen Zaehlern
  mgd-daten strom zusammenfassung    Tarif + Ertrag in Kurzform
  Optionen: --csv PFAD (Zaehlerdatei, sonst Env MGD_STROM_TAGE_CSV), --json, --live (Fronius-Jetztwert dazunehmen)
Env: MGD_STROM_ORDNER, MGD_STROM_VERBUND_PDF, MGD_STROM_CACHE, MGD_STROM_OFFLINE=1 (nur Cache), MGD_STROM_FRONIUS (Standard 192.168.0.44)."""
import csv
import datetime as dt
import glob
import html
import json
import os
import re
import statistics
import subprocess
import sys
import time
import urllib.request

HOME = os.path.expanduser("~")
ORDNER = os.environ.get("MGD_STROM_ORDNER") or os.path.join(HOME, "ANDREAS_PC/PRIVAT/Bauprojekte/120711 Feldkirchen Au")
CSV_STANDARD = os.path.join(HOME, ".local/share/pv-tagebuch/tage.csv")
CACHE = os.environ.get("MGD_STROM_CACHE") or os.path.join(HOME, ".cache/mgd-strom")
FRONIUS = os.environ.get("MGD_STROM_FRONIUS", "192.168.0.44")
LAT, LON = 47.01, 15.50
MON = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"]
TAGE_IM_MONAT = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
UST = 1.2


# ---------------------------------------------------------------- Helfer
def zahl(s):
    """'1.396,50' / '0,134465' / '11 165' -> float"""
    s = re.sub(r"[\s  ]", "", s)
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    return float(s)


def datum(s):
    return dt.datetime.strptime(s, "%d.%m.%Y").date()


def jetzt():
    return dt.datetime.now().strftime("%d.%m.%Y %H:%M")


def finde(muster):
    """neueste Datei, die zum Glob passt"""
    treffer = glob.glob(muster, recursive=True)
    return max(treffer, key=os.path.getmtime) if treffer else None


def pdf_text(pfad):
    return subprocess.run(["pdftotext", "-layout", pfad, "-"], capture_output=True, text=True, timeout=60).stdout


def stand(pfad):
    return dt.datetime.fromtimestamp(os.path.getmtime(pfad)).strftime("%d.%m.%Y")


def stand_zeit(p):
    return dt.datetime.fromtimestamp(os.path.getmtime(p)).strftime("%d.%m.%Y %H:%M")


def web(url, schluessel, ttl_h=6.0):
    """(text, herkunft) mit Cache; offline oder Netzfehler -> Cache (herkunft nennt es) oder (None, grund)"""
    os.makedirs(CACHE, exist_ok=True)
    cp = os.path.join(CACHE, re.sub(r"[^A-Za-z0-9._-]", "_", schluessel))
    lies = lambda: open(cp, encoding="utf-8").read()
    if os.path.exists(cp) and ((time.time() - os.path.getmtime(cp)) < ttl_h * 3600 or os.environ.get("MGD_STROM_OFFLINE")):
        return lies(), "Cache vom " + stand_zeit(cp)
    if os.environ.get("MGD_STROM_OFFLINE"):
        return None, "offline und kein Cache"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 mgd-strom"})
        with urllib.request.urlopen(req, timeout=60) as r:
            roh = r.read()
        open(cp, "wb").write(roh)
        return roh.decode("utf-8", "replace"), "live " + jetzt()
    except Exception as e:  # noqa: BLE001
        if os.path.exists(cp):
            return lies(), "Cache vom %s (Netz: %s)" % (stand_zeit(cp), type(e).__name__)
        return None, "Netzfehler %s" % type(e).__name__


def text_aus_html(h):
    t = re.sub(r"<script.*?</script>|<style.*?</style>", "", h, flags=re.S)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t)))


# ---------------------------------------------------------------- Verbund-Rechnung
def verbund(pfad=None):
    pfad = pfad or os.environ.get("MGD_STROM_VERBUND_PDF") or finde(HOME + "/ANDREAS_PC/PRIVAT/Sonstige Schreiben/**/Anlage_Stromrechnung_Verbund*.pdf")
    if not pfad or not os.path.exists(pfad):
        return {"fehler": "Verbund-Rechnung nicht gefunden"}
    t = pdf_text(pfad)
    L = t.splitlines()
    d = {"datei": pfad, "stand_datei": stand(pfad)}
    m = re.search(r"Abrechnungszeitraum:\s*(\d\d\.\d\d\.\d{4})\s*-\s*(\d\d\.\d\d\.\d{4})", t)
    d["zeitraum"] = (m.group(1), m.group(2)) if m else ("?", "?")
    for key, pat in (("verbrauch_kwh", r"Stromverbrauch:\s*([\d.,]+) kWh"), ("gesamt_brutto", r"Ihre Gesamtkosten inkl\. USt\.\s+([\d.,]+)"), ("netznutzung_kw", r"Ausmaß der Netznutzung:\s*([\d,]+) kW")):
        m = re.search(pat, t)
        d[key] = zahl(m.group(1)) if m else None
    m = re.search(r"Rechnungsdatum:\s*(\d\d\.\d\d\.\d{4})", t)
    d["rechnungsdatum"] = m.group(1) if m else "?"
    m = re.search(r"Produktname:\s*(.+)", t)
    d["produkt"] = m.group(1).strip() if m else "?"

    def zeilen(label):
        pat = re.compile(r"^\s*" + label + r"\s+(\d\d\.\d\d\.\d{4}) - (\d\d\.\d\d\.\d{4})\s+(-?[\d.]*,\d+)\s+(\S+)\s+(-?[\d.]*,\d+)\s+(-?[\d.]*,\d+)")
        return [dict(von=datum(m.group(1)), bis=datum(m.group(2)), menge=zahl(m.group(3)), einheit=m.group(4), preis=zahl(m.group(5)), betrag=zahl(m.group(6)))
                for m in (pat.match(ln) for ln in L) if m]
    for key, label in (("arbeitspreis", "Arbeitspreis"), ("grundpreis", "Energie Grundpreis"), ("leistungspreis", "Leistungspreis"), ("netznutzung", "Netznutzungsentgelt"),
                       ("netzverlust", "Netzverlustentgelt"), ("messung", "Entgelt für Messleistungen"), ("energieabgabe", "Energieabgabe")):
        z = zeilen(label)
        d[key] = z[-1]["preis"] if z else None            # zuletzt gueltiger Preis (EUR/Monat bzw. EUR/kWh netto)
    if any(d[k] is None for k in ("arbeitspreis", "grundpreis", "leistungspreis", "netznutzung", "netzverlust", "messung", "energieabgabe")):
        d["fehler"] = "Rechnung nicht vollstaendig lesbar (Aufbau geaendert?)"
        return d
    pat = re.compile(r"^\s*Gestützter Preis §36 ElWG\s*-?\s*(\d\d\.\d\d\.\d{4}) - (\d\d\.\d\d\.\d{4})\s+(-?[\d.]*,\d+)\s+kWh\s+(-?[\d.]*,\d+)\s+(-?[\d.]*,\d+)")
    soz = {}
    for i, ln in enumerate(L):
        m = pat.match(ln)
        if not m:
            continue
        nxt = " ".join(L[i + 1:i + 3])
        art = "ruecknahme" if zahl(m.group(5)) < 0 else ("unterer" if "unterer" in nxt else ("oberer" if "oberer" in nxt else "?"))
        soz[art] = dict(von=datum(m.group(1)), bis=datum(m.group(2)), kwh=zahl(m.group(3)), preis=zahl(m.group(4)), betrag=zahl(m.group(5)))
    d["sozial"] = soz
    if "unterer" in soz:
        tage = (soz["unterer"]["bis"] - soz["unterer"]["von"]).days + 1
        d["sozial_tage"] = tage
        d["kontingent_jahr_kwh"] = round(soz["unterer"]["kwh"] / tage * 365, 1)     # aus der Rechnung zurueckgerechnet (aliquot nach Tagen)
        d["sozial_unterer_ct"] = soz["unterer"]["preis"] * 100
        d["sozial_oberer_ct"] = soz["oberer"]["preis"] * 100 if "oberer" in soz else None
    else:
        d["fehler"] = "Sozialtarif-Zeilen in der Rechnung nicht gefunden"
    return d


# ---------------------------------------------------------------- OeMAG, E-Control
def oemag_vertrag():
    pfad = finde(ORDNER + "/**/Vertrag_MPV.pdf")
    if not pfad:
        return {"fehler": "OeMAG-Vertrag nicht gefunden"}
    t = pdf_text(pfad)

    def g(p):
        m = re.search(p, t)
        return m.group(1).strip() if m else None
    return {"datei": pfad, "stand_datei": stand(pfad), "kwp": zahl(g(r"Modulspitzenleistung:\s+([\d,]+) kWp") or "0"), "steuertyp": g(r"Steuertyp:\s+(\S+)"),
            "eigenversorgung_pct": g(r"Eigenversorgungsanteil:\s+(\d+) %"), "einspeisetyp": g(r"Einspeisetyp:\s+(.+)"), "vertrag_datum": g(r"Der Vertrag wurde am (\d\d\.\d\d\.\d{4}) abgeschlossen")}


def oemag_preise():
    h, herk = web("https://www.oem-ag.at/marktpreis", "oemag_marktpreis.html", ttl_h=6)
    if not h:
        return {"fehler": herk}
    t = text_aus_html(h)
    m = re.search(r"Marktpreise (\d{4}) Monat", t)
    namen = ["Jänner", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]
    monate = {}
    for i, n in enumerate(namen, 1):
        mm = re.search(n + r" ([\d,]+) ct/kWh", t)
        if mm:
            monate[i] = zahl(mm.group(1))
    ab = re.search(r"Photovoltaik und andere Energieträger ([\d,]+) ct/kWh\. Dementsprechend", t)
    return {"jahr": int(m.group(1)) if m else dt.date.today().year, "monate": monate, "ausgleichsenergie_pv_ct": zahl(ab.group(1)) if ab else None, "herkunft": herk,
            "quelle": "https://www.oem-ag.at/marktpreis"}


def referenzwerte():
    out, herk_all = {}, []
    for url, key in (("https://www.e-control.at/marktteilnehmer/strom/strommarkt/preise/oberer_referenzwert_par36abs4", "ec_ref.html"),
                     ("https://www.e-control.at/oberer-referenzwert-fuer-den-gestuetzten-preis-archiv", "ec_ref_archiv.html")):
        h, herk = web(url, key, ttl_h=12)
        herk_all.append(herk)
        if not h:
            continue
        t = text_aus_html(h)
        for m in re.finditer(r"obere Referenzwert für das (\d)\. Quartal (\d{4}) beträgt:?\s*[\d,]+ Euro/MWh bzw\. ([\d,]+) Cent/kWh", t):
            out[(int(m.group(2)), int(m.group(1)))] = zahl(m.group(3))
        teile = re.split(r"Ermittlung des oberen Referenzwertes für das (\d)\. Quartal (\d{4})", t)        # Archivseite: Rechentabelle je Quartal
        for i in range(1, len(teile) - 2, 3):
            mm = re.search(r"80%\s+[\d,]+\s+([\d,]+)", teile[i + 2])
            if mm:
                out.setdefault((int(teile[i + 1]), int(teile[i])), round(zahl(mm.group(1)) / 10, 2))
    return {"werte": {"%d/Q%d" % k: v for k, v in sorted(out.items())}, "herkunft": "; ".join(herk_all),
            "quelle": "https://www.e-control.at/marktteilnehmer/strom/strommarkt/preise/oberer_referenzwert_par36abs4"}


# ---------------------------------------------------------------- GAT / PV*SOL
def gat():
    pfad = finde(ORDNER + "/**/GattPV-Anlage.pdf")
    if not pfad:
        return {"fehler": "GAT-Berechnung nicht gefunden"}
    t = pdf_text(pfad)

    def g(p):
        m = re.search(p, t)
        return m.group(1) if m else None
    try:
        d = {"datei": pfad, "stand_datei": stand(pfad), "kwp": zahl(g(r"PV-Generatorleistung\s+([\d,]+) kWp")), "module": int(g(r"Anzahl PV-Module\s+(\d+)")),
             "jahr_kwh": zahl(g(r"PV-Generatorenergie \(AC-Netz\)\s+([\d   ]+) kWh/Jahr")), "spez_kwh_kwp": zahl(g(r"Spez\. Jahresertrag\s+([\d   ,]+) kWh/kWp")),
             "abschattung_pct": zahl(g(r"Ertragsminderung durch Abschattung\s+([\d,]+) %")), "neigung": g(r"Neigung\s+(\d+) °"), "ausrichtung": (g(r"Ausrichtung\s+(.+)") or "").strip(),
             "modul_wp": int(g(r"(\d{3})TGM") or 0) or None, "einspeisung_kwh": zahl(g(r"Netzeinspeisung\s+([\d   ]+) kWh/Jahr") or "0")}
    except (TypeError, ValueError):
        return {"fehler": "GAT-Berechnung nicht lesbar (Aufbau geaendert?)"}
    d["monate"], d["monate_methode"] = gat_monate(pfad, d["jahr_kwh"])
    return d


def gat_monate(pfad, jahr_kwh):
    """Monatswerte der PV-Generatorenergie: stehen nur im Balkendiagramm 'Ertragsprognose mit Verbrauch' (Rasterbild).
    Das Bild wird aus dem PDF geholt (pdfimages) und die gelben Balken werden pixelgenau gegen die Gitterlinien (2000 ... -2000 kWh) ausgemessen."""
    try:
        from PIL import Image
        import numpy as np
    except ImportError:
        return None, "PIL/numpy fehlen"
    os.makedirs(CACHE, exist_ok=True)
    schluessel = os.path.join(CACHE, "gat_monate_%d_%d.json" % (int(os.path.getmtime(pfad)), os.path.getsize(pfad)))
    if os.path.exists(schluessel):                                      # gleiche PDF -> gleiche Messung (parallele Aufrufe, Tempo)
        try:
            c = json.load(open(schluessel))
            return c["werte"], c["methode"]
        except (OSError, ValueError, KeyError):
            pass
    import tempfile
    ordner = tempfile.mkdtemp(prefix="gatbild-", dir=CACHE)             # eigener Ordner je Aufruf: parallele Aufrufe stoeren sich nicht
    try:
        werte, methode = _gat_monate_messen(pfad, jahr_kwh, ordner)
    finally:
        import shutil
        shutil.rmtree(ordner, ignore_errors=True)
    if werte:
        try:
            tmp = schluessel + ".%d.tmp" % os.getpid()
            json.dump({"werte": werte, "methode": methode}, open(tmp, "w"))
            os.replace(tmp, schluessel)
        except OSError:
            pass
    return werte, methode


def _gat_monate_messen(pfad, jahr_kwh, ordner):
    from PIL import Image
    import numpy as np
    im = None
    for seite in (8, 7, 9, 6, 10):
        for f in glob.glob(ordner + "/*"):
            os.remove(f)
        subprocess.run(["pdfimages", "-png", "-f", str(seite), "-l", str(seite), pfad, os.path.join(ordner, "s")], capture_output=True, timeout=60)
        bilder = sorted(glob.glob(ordner + "/s-*.png"), key=os.path.getsize, reverse=True)
        if bilder:
            cand = np.array(Image.open(bilder[0]).convert("RGB")).astype(int)
            if cand.shape[1] > 1000:
                im = cand
                break
    if im is None:
        return None, "Diagramm nicht gefunden"
    h = im.shape[0]
    gelb = (im[:, :, 0] > 235) & (im[:, :, 1] > 170) & (im[:, :, 1] < 240) & (im[:, :, 2] < 90)
    xs = np.where(gelb[100:int(h * .7)].any(axis=0))[0]
    cl, s, p = [], xs[0], xs[0]
    for x in xs[1:]:
        if x != p + 1:
            cl.append((s, p))
            s = x
        p = x
    cl.append((s, p))
    cl = [c for c in cl if c[1] - c[0] > 15 and c[0] > 150]            # Legende links ausgeschlossen
    if len(cl) != 12:
        return None, "%d statt 12 Balken erkannt" % len(cl)
    col = im[:, (cl[0][1] + cl[1][0]) // 2]                             # Spalte zwischen zwei Balken: nur Gitterlinien
    zeilen = [y for y in range(int(h * .8)) if abs(col[y] - 255).sum() > 15]
    gruppen = []
    for y in zeilen:
        if gruppen and y - gruppen[-1][-1] <= 1:
            gruppen[-1].append(y)
        else:
            gruppen.append([y])
    lin = [sum(g_) / len(g_) for g_ in gruppen]                         # 2000, 1500, 1000, 500, 0, -500 ...
    if len(lin) < 5:
        return None, "Gitterlinien nicht erkannt"
    px_je_kwh = (lin[4] - lin[0]) / 2000.0
    werte = []
    for a, b in cl:
        tops = []
        for x in range(a + 4, b - 3):
            ys = np.where(gelb[:, x])[0]
            ys = ys[ys > 100]
            if len(ys):
                tops.append(ys.min())
        werte.append(round((lin[4] - statistics.median(tops)) / px_je_kwh))
    summe = sum(werte)
    return werte, "Pixelmessung des Balkendiagramms (Seite %d, Gitterlinien 2000/0 kWh als Achsen-Annahme); Summe %d kWh vs. Jahresertrag %.0f kWh (%+.1f %%), Genauigkeit ca. +-25 kWh je Monat" % (seite, summe, jahr_kwh, (summe / jahr_kwh - 1) * 100)


def rechnung_foerder():
    out = {}
    p = finde(ORDNER + "/**/Rechnung 2612757.pdf")
    if p:
        t = pdf_text(p)
        m, m2 = re.search(r"PV-Anlage ([\d,]+) kWp", t), re.search(r"Stromspeicher ([\d,]+) kWh", t)
        out["rechnung"] = {"datei": p, "kwp": zahl(m.group(1)) if m else None, "speicher_kwh": zahl(m2.group(1)) if m2 else None}
    p = finde(ORDNER + "/**/VertragFörderung*.pdf")
    if p:
        m = re.search(r"PV Engpassleistung:\s+([\d,]+) kWp", pdf_text(p))
        out["foerdervertrag"] = {"datei": p, "kwp": zahl(m.group(1)) if m else None}
    return out


# ---------------------------------------------------------------- Befehl vertraege
def cmd_vertraege(opt):
    v, o, op, ref, ga, rf = verbund(), oemag_vertrag(), oemag_preise(), referenzwerte(), gat(), rechnung_foerder()
    L = ["STROM-VERTRAEGE (frisch gelesen %s)" % jetzt()]
    if "fehler" in v:
        L.append("Verbund: " + v["fehler"])
    else:
        L.append("VERBUND (Quelle: %s, Dateistand %s, Rechnungsdatum %s, Zeitraum %s-%s, Verbrauch %.0f kWh, %s):" % (
            os.path.basename(v["datei"]), v["stand_datei"], v["rechnungsdatum"], v["zeitraum"][0], v["zeitraum"][1], v["verbrauch_kwh"], v["produkt"]))
        L.append("  Arbeitspreis %.2f ct/kWh netto, Grundpreis %.2f EUR/Monat, Netznutzung %.3f ct/kWh, Netzverlust %.3f ct/kWh, Energieabgabe %.3f ct/kWh, Leistungspreis %.2f EUR/Monat, "
                 "Messung %.2f EUR/Monat (alles netto, +20 %% USt; jeweils der zuletzt gueltige Preis der Rechnung)" % (
                     v["arbeitspreis"] * 100, v["grundpreis"], v["netznutzung"] * 100, v["netzverlust"] * 100, v["energieabgabe"] * 100, v["leistungspreis"], v["messung"]))
        L.append("  Sozialtarif (Stuetzung par. 36 ElWG): Kontingent %.0f kWh/Jahr ALIQUOT NACH TAGEN des Abrechnungszeitraums (Rechnung: %.2f kWh fuer %d Tage), unterer Referenzwert %.2f ct/kWh netto, "
                 "darueber oberer Referenzwert %.2f ct (Zeitraum %s-%s); die Ruecknahme %.4f ct/kWh enthaelt den Energie-Grundpreis -> im gestuetzten Zeitraum faellt kein Grundpreis an." % (
                     v["kontingent_jahr_kwh"], v["sozial"]["unterer"]["kwh"], v["sozial_tage"], v["sozial_unterer_ct"], v["sozial_oberer_ct"] or 0,
                     v["sozial"]["unterer"]["von"].strftime("%d.%m.%Y"), v["sozial"]["unterer"]["bis"].strftime("%d.%m.%Y"), v["sozial"]["ruecknahme"]["preis"] * 100 if "ruecknahme" in v["sozial"] else 0))
    L.append("E-CONTROL oberer Referenzwert (par. 36 Abs. 4 ElWG; %s): " % ref["herkunft"] + (", ".join("%s %.2f ct" % (k, x) for k, x in ref["werte"].items()) or "nicht lesbar")
             + "; der Wert fuer das Folgequartal erscheint gegen Ende des Vorquartals; Quelle " + ref["quelle"])
    if "fehler" in o:
        L.append("OeMAG-Vertrag: " + o["fehler"])
    else:
        L.append("OEMAG-VERTRAG (Quelle %s, Dateistand %s): Marktpreis-Vertrag, %.2f kWp, %s, Steuertyp %s (USt 0 %% -> brutto = netto), Eigenversorgungsanteil %s %%, abgeschlossen %s." % (
            os.path.basename(o["datei"]), o["stand_datei"], o["kwp"], o["einspeisetyp"], o["steuertyp"], o["eigenversorgung_pct"], o["vertrag_datum"]))
    if "fehler" in op:
        L.append("OeMAG-Marktpreise: " + op["fehler"])
    else:
        fehl = [MON[m - 1] for m in range(1, 13) if m not in op["monate"]]
        L.append("OEMAG-MARKTPREIS %d PV ct/kWh (%s; %s): " % (op["jahr"], op["quelle"], op["herkunft"]) + ", ".join("%s %.3f" % (MON[m - 1], x) for m, x in sorted(op["monate"].items()))
                 + "; noch nicht veroeffentlicht: " + (", ".join(fehl) or "keiner") + " (Monatspreis wird nachtraeglich im Folgemonat ermittelt)."
                 + (" Von der Marktpreis-Basis wird der Aufwand Ausgleichsenergie %.3f ct abgezogen; April-Juli gilt 60 %% des Marktpreises." % op["ausgleichsenergie_pv_ct"] if op["ausgleichsenergie_pv_ct"] else ""))
    if "fehler" in ga:
        L.append("GAT: " + ga["fehler"])
    else:
        L.append("GAT/PV*SOL (Quelle %s, Dateistand %s): %.2f kWp, %d Module (%s Wp), %s, %s Grad Neigung, Jahresertrag %.0f kWh (%.1f kWh/kWp, Abschattung %.1f %%), Netzeinspeisung %.0f kWh/Jahr." % (
            os.path.basename(ga["datei"]), ga["stand_datei"], ga["kwp"], ga["module"], ga["modul_wp"], ga["ausrichtung"], ga["neigung"], ga["jahr_kwh"], ga["spez_kwh_kwp"], ga["abschattung_pct"], ga["einspeisung_kwh"]))
        L.append("  GAT-Monatswerte PV-Generatorenergie kWh (" + ga["monate_methode"] + "): " + (", ".join("%s %d" % (MON[i], x) for i, x in enumerate(ga["monate"])) if ga["monate"] else "nicht lesbar"))
    for k, n in (("rechnung", "Rechnung 2612757"), ("foerdervertrag", "Foerdervertrag")):
        if k in rf:
            L.append("%s (%s): %s kWp%s" % (n, os.path.basename(rf[k]["datei"]), rf[k]["kwp"], (", Speicher %s kWh" % rf[k]["speicher_kwh"]) if rf[k].get("speicher_kwh") else ""))
    if "rechnung" in rf and rf["rechnung"]["kwp"] and "fehler" not in ga and ga.get("modul_wp"):
        L.append("  Abweichung: Rechnung %.2f kWp = %.0f Module a %d Wp, PV*SOL rechnete %d Module (%.2f kWp), Foerdervertrag %s kWp -> Ertragsprognose bei 22 Modulen ca. x %.3f hoeher." % (
            rf["rechnung"]["kwp"], rf["rechnung"]["kwp"] * 1000 / ga["modul_wp"], ga["modul_wp"], ga["module"], ga["kwp"], rf.get("foerdervertrag", {}).get("kwp"), rf["rechnung"]["kwp"] / ga["kwp"]))
    return "\n".join(L), {"verbund": v, "oemag": o, "oemag_preise": op, "referenz": ref, "gat": ga, "rechnung": rf}


# ---------------------------------------------------------------- Tarif
def netz_ct(v):
    return (v["netznutzung"] + v["netzverlust"] + v["energieabgabe"]) * 100


def bezug_preise(v):
    """ct/kWh brutto aus der Rechnung"""
    return {"netz_abgabe_ct_netto": netz_ct(v), "normal": (v["arbeitspreis"] * 100 + netz_ct(v)) * UST, "sozial": (v["sozial_unterer_ct"] + netz_ct(v)) * UST}


def arbeitskosten(v, kwh, sozial, ref_ct):
    """EUR brutto nur arbeitsabhaengig (Energie + Netz/Verlust/Abgabe), ohne Fixkosten. Sozialtarif: Kontingent zu unterem Referenzwert, Rest min(Vertrag, oberer Referenzwert)"""
    ap = v["arbeitspreis"] * 100
    if sozial:
        q = min(kwh, v["kontingent_jahr_kwh"])
        e = q * v["sozial_unterer_ct"] / 100 + (kwh - q) * min(ap, ref_ct) / 100
    else:
        e = kwh * ap / 100
    return (e + kwh * netz_ct(v) / 100) * UST


def fixkosten(v, sozial):
    """EUR brutto/Jahr: Leistungs- + Messpreis; Grundpreis nur ohne Sozialtarif (in der Ruecknahme enthalten)"""
    return ((v["leistungspreis"] + v["messung"]) * 12 + (0 if sozial else v["grundpreis"] * 12)) * UST


def kosten_jahr(v, kwh, sozial, ref_ct):
    return arbeitskosten(v, kwh, sozial, ref_ct) + fixkosten(v, sozial)


def modell_pv():
    """Netzbezug/Einspeisung mit PV+Akku aus der Modellrechnung (erg.json)"""
    p = finde(ORDNER + "/**/zusatzakku-simulation*/erg.json")
    if not p:
        return None
    b = json.load(open(p))["basis"]
    return {"datei": p, "stand_datei": stand(p), "bezug": b["netzbezug"], "einsp": b["einspeisung"], "last": b["last"], "pv": b["pv"], "monate": b["monate"]}


def einspeise_mittel_ct(op, gewichte):
    """gewichteter OeMAG-Jahresdurchschnitt; fehlende Monate = Mittel der bekannten (Annahme)"""
    mo = dict(op["monate"])
    mittel = sum(mo.values()) / len(mo)
    fehl = [m for m in range(1, 13) if m not in mo]
    for m in fehl:
        mo[m] = mittel
    return sum(mo[m] * gewichte[m - 1] for m in range(1, 13)) / sum(gewichte), fehl


def cmd_tarif(opt):
    v, op, ref, ga, mp = verbund(), oemag_preise(), referenzwerte(), gat(), modell_pv()
    if "fehler" in v:
        return v["fehler"], {}
    bp = bezug_preise(v)
    ap = v["arbeitspreis"] * 100
    refmin = min(ref["werte"].values()) if ref["werte"] else ap
    L = ["STROM-TARIF (frisch gerechnet %s; Quellen: Verbund-Rechnung %s Stand %s, OeMAG-Website %s, E-Control %s)" % (jetzt(), os.path.basename(v["datei"]), v["stand_datei"], op.get("herkunft"), ref["herkunft"])]
    L.append("BEZUG brutto je kWh: normal %.2f ct = (%.2f Arbeitspreis + %.3f Netz/Verlust/Energieabgabe) x 1,2; im Sozialtarif-Kontingent %.2f ct = (%.2f + %.3f) x 1,2; "
             "ueber dem Kontingent min(Vertragspreis %.2f ct, oberer Referenzwert) + Netz, Referenzwerte: %s." % (
                 bp["normal"], ap, bp["netz_abgabe_ct_netto"], bp["sozial"], v["sozial_unterer_ct"], bp["netz_abgabe_ct_netto"], ap, ", ".join("%s %.2f ct" % (k, x) for k, x in ref["werte"].items())))
    L.append("  Fixkosten zusaetzlich: Grundpreis %.2f EUR/Monat netto (%.2f brutto; entfaellt im Sozialtarif), Leistungspreis %.2f + Messung %.2f EUR/Monat netto = %.2f EUR/Jahr brutto." % (
        v["grundpreis"], v["grundpreis"] * UST, v["leistungspreis"], v["messung"], (v["leistungspreis"] + v["messung"]) * 12 * UST))
    L.append("SOZIALTARIF-REGEL (aus der Rechnung geprueft, nicht geraten): gilt NICHT als Monatsdeckel, sondern als Jahreskontingent %.0f kWh ALIQUOT NACH TAGEN des ABRECHNUNGSZEITRAUMS "
             "(Rechnung: %.2f kWh fuer %d Tage = 2.900 x %d/365). Verbrauch darueber im selben Zeitraum wird zum oberen Referenzwert (in der Rechnung %.2f ct) bzw. Vertragspreis abgerechnet, "
             "was niedriger ist. Das Kontingent wird ueber den ganzen Abrechnungszeitraum summiert (bei Jahresrechnung gleichen Sommerrest und Winterspitze sich aus); als Monatswert ca. %.0f kWh. "
             "Ob ein Anbieter mit Monatsabrechnung (Spot) monatlich aliquotiert, steht NICHT in der Rechnung: offen." % (
                 v["kontingent_jahr_kwh"], v["sozial"]["unterer"]["kwh"], v["sozial_tage"], v["sozial_tage"], v["sozial_oberer_ct"] or 0, v["kontingent_jahr_kwh"] / 12))
    ep = None
    if "fehler" not in op and op["monate"]:
        gew = [mp["monate"].get(str(m), {}).get("einsp", 0) for m in range(1, 13)] if mp else (ga["monate"] if ga.get("monate") else [1] * 12)
        ep, fehl = einspeise_mittel_ct(op, gew)
        letzt = max(op["monate"])
        L.append("EINSPEISUNG (OeMAG Marktpreis-Vertrag, Steuertyp 0 %% -> brutto = netto; ANNAHME: Privatanlage ohne USt-Pflicht): aktuellster Monatspreis %s %.3f ct/kWh; Jahresmittel %d %.2f ct/kWh "
                 "gewichtet mit der Einspeisung der Modellrechnung (fehlende Monate %s = Mittel der bekannten, ANNAHME). Der Monatspreis wird nachtraeglich ermittelt, ausgezahlt wird danach durch die OeMAG "
                 "(Auszahlungstag steht nicht im Vertrag: bei OeMAG nachsehen)." % (MON[letzt - 1], op["monate"][letzt], op["jahr"], ep, ", ".join(MON[m - 1] for m in fehl) or "keine"))
        L.append("  Monatspreise ct/kWh: " + ", ".join("%s %.2f" % (MON[m - 1], op["monate"][m]) for m in sorted(op["monate"])))
    L.append("JAHRESKOSTEN brutto inkl. Fixkosten:")
    res = {}

    def zeile(name, kwh):
        k_ohne, k_lo, k_hi = kosten_jahr(v, kwh, False, 0), kosten_jahr(v, kwh, True, refmin), kosten_jahr(v, kwh, True, ap)
        L.append("  %s %.0f kWh Bezug: ohne Sozialtarif %.0f EUR; mit Sozialtarif %.0f-%.0f EUR (Spanne: oberer Referenzwert fuer die Menge ueber dem Kontingent zwischen %.2f ct [niedrigster bekannter Quartalswert] "
                 "und Vertragspreis %.2f ct)." % (name, kwh, k_ohne, k_lo, k_hi, refmin, ap))
        return k_ohne, k_lo, k_hi
    ohne_pv = res["ohne_pv"] = zeile("(1) OHNE PV, Haushalt", 8000)
    if mp and ep:
        kb = res["mit_pv"] = zeile("(2) MIT PV+Akku (Modellrechnung %s, Stand %s)" % (os.path.basename(os.path.dirname(mp["datei"])), mp["stand_datei"]), mp["bezug"])
        erl = res["erloes"] = mp["einsp"] * ep / 100
        L.append("  Einspeise-Erloes: %.0f kWh x %.2f ct = %.0f EUR (OeMAG, brutto = netto, Annahme s. o.)." % (mp["einsp"], ep, erl))
        L.append("  UNTERM STRICH mit PV+Akku+Sozialtarif: Bezug %.0f-%.0f EUR minus Einspeisung %.0f EUR = %.0f bis %.0f EUR Stromkosten pro Jahr; ohne Sozialtarif %.0f - %.0f = %.0f EUR." % (
            kb[1], kb[2], erl, kb[1] - erl, kb[2] - erl, kb[0], erl, kb[0] - erl))
        L.append("  Zum Vergleich ohne PV mit Sozialtarif %.0f-%.0f EUR -> PV+Akku spart ca. %.0f-%.0f EUR/Jahr (Modell, nicht gemessen; Bezug %.0f kWh und Einspeisung %.0f kWh stammen aus der Simulation)." % (
            ohne_pv[1], ohne_pv[2], ohne_pv[1] - (kb[2] - erl), ohne_pv[2] - (kb[1] - erl), mp["bezug"], mp["einsp"]))
    else:
        L.append("  (2) MIT PV: Modellrechnung (zusatzakku-simulation/erg.json) oder OeMAG-Preise nicht verfuegbar.")
    kurz = ["KURZANTWORT (so uebernehmen, Details darunter):",
            "- ZAHLST DU: Bezug %.2f ct/kWh brutto normal; %.2f ct/kWh brutto im Sozialtarif-Kontingent (%.0f kWh/Jahr); darueber min(Vertragspreis %.2f ct, oberer Referenzwert %.2f-%.2f ct) + Netz = %.2f-%.2f ct brutto." % (
                bp["normal"], bp["sozial"], v["kontingent_jahr_kwh"], ap, refmin, ap, (refmin + netz_ct(v)) * UST, bp["normal"]),
            "- SOZIALTARIF gilt NICHT pro Monat, sondern als Jahreskontingent %.0f kWh aliquot nach Tagen des Abrechnungszeitraums (Rechnung: %.2f kWh fuer %d Tage); als Monatswert nur ca. %.0f kWh; kein Grundpreis im gestuetzten Zeitraum." % (
                v["kontingent_jahr_kwh"], v["sozial"]["unterer"]["kwh"], v["sozial_tage"], v["kontingent_jahr_kwh"] / 12)]
    if ep:
        kurz.append("- BEKOMMST DU: OeMAG Marktpreis, brutto = netto (Steuertyp 0 %%, Annahme: keine USt): Jahresmittel %.2f ct/kWh gewichtet; aktuellster Monat %s %.3f ct/kWh. WANN: der Monatspreis wird erst im Folgemonat nachtraeglich ermittelt und veroeffentlicht (%s steht noch aus, kommt Anfang des Folgemonats), die Abrechnung/Auszahlung durch die OeMAG folgt danach; einen Auszahlungstag nennt der Vertrag nicht (Annahme: monatliche Abrechnung im Nachhinein)." % (
            ep, MON[max(op["monate"]) - 1], op["monate"][max(op["monate"])], MON[max(op["monate"]) % 12] if op["monate"] else "der laufende Monat"))
    if mp and ep:
        kurz.append("- JAHRESKOSTEN: ohne PV %.0f-%.0f EUR mit Sozialtarif (%.0f EUR ohne); MIT PV+Akku: Bezug %.0f EUR minus Einspeiseerloes %.0f EUR = unterm Strich nur ca. %.0f EUR Stromkosten pro Jahr (ohne Sozialtarif %.0f EUR)." % (
            ohne_pv[1], ohne_pv[2], ohne_pv[0], kb[2], erl, kb[2] - erl, kb[0] - erl))
    L[1:1] = kurz
    L.append("Annahmen: Jahresabrechnung; Verbrauch ohne PV 8.000 kWh (Rechnung: %.0f kWh im Zeitraum %s-%s); Referenzwert fuer Q1/27 noch nicht veroeffentlicht (Spanne deckt das ab); Preise bleiben gleich." % (
        v["verbrauch_kwh"], v["zeitraum"][0], v["zeitraum"][1]))
    return "\n".join(L), res


# ---------------------------------------------------------------- Zaehlerdatei, Ertrag
COLS = ("pv_kwh", "einspeisung_kwh", "netzbezug_kwh", "akku_geladen_kwh", "akku_entladen_kwh")


def lade_csv(pfad):
    rows = []
    with open(pfad, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            try:
                rows.append({"datum": dt.date.fromisoformat(r["datum"]), **{c: float(r[c]) for c in COLS}})
            except (KeyError, TypeError, ValueError):
                continue
    return sorted(rows, key=lambda r: r["datum"])


def fronius_jetzt():
    try:
        with urllib.request.urlopen("http://%s/solar_api/v1/GetPowerFlowRealtimeData.fcgi" % FRONIUS, timeout=6) as r:
            s = json.load(r)["Body"]["Data"]["Site"]
        return {"e_total_kwh": s["E_Total"] / 1000.0, "p_pv_w": s["P_PV"], "zeit": jetzt()}
    except Exception as e:  # noqa: BLE001
        return {"fehler": type(e).__name__}


def strahlung_tage(von, bis):
    """({datum: MJ/m2}, herkunft): Tagessumme Globalstrahlung (Open-Meteo Archive)"""
    url = "https://archive-api.open-meteo.com/v1/archive?latitude=%s&longitude=%s&start_date=%s&end_date=%s&daily=shortwave_radiation_sum&timezone=Europe%%2FVienna" % (LAT, LON, von, bis)
    h, herk = web(url, "om_daily_%s_%s.json" % (von, bis), ttl_h=3 if bis >= dt.date.today().isoformat()[:8] + "01" else 24 * 30)
    if not h:
        return None, herk
    j = json.loads(h)["daily"]
    return {dt.date.fromisoformat(a): b for a, b in zip(j["time"], j["shortwave_radiation_sum"]) if b is not None}, herk


def klima_mittel(d, tag, fenster=7, jahre=(2011, 2025)):
    werte = []
    for y in range(jahre[0], jahre[1] + 1):
        try:
            mitte = dt.date(y, tag.month, tag.day)
        except ValueError:
            continue
        werte += [d[mitte + dt.timedelta(days=k)] for k in range(-fenster, fenster + 1) if mitte + dt.timedelta(days=k) in d]
    return sum(werte) / len(werte) if werte else None


def ertrag_vergleich(csv_pfad, live=False, ga=None):
    rows = lade_csv(csv_pfad)
    if len(rows) < 2:
        return None, "weniger als zwei Zaehlerstaende in " + csv_pfad
    ga = ga or gat()
    if "fehler" in ga or not ga.get("monate"):
        return None, "GAT-Monatswerte nicht verfuegbar (%s)" % (ga.get("fehler") or ga.get("monate_methode"))
    a, b = rows[0], rows[-1]
    tage = [a["datum"] + dt.timedelta(days=i) for i in range(1, (b["datum"] - a["datum"]).days + 1)]   # Zaehlerstand erster Tag -> Zaehlerstand letzter Tag
    real = b["pv_kwh"] - a["pv_kwh"]
    gat_roh = sum(ga["monate"][t.month - 1] / TAGE_IM_MONAT[t.month - 1] for t in tage)
    S, herkS = strahlung_tage(tage[0].isoformat(), min(tage[-1], dt.date.today()).isoformat()) if tage[0] <= dt.date.today() else (None, "Zeitraum liegt in der Zukunft")
    K, herkK = strahlung_tage("2011-01-01", "2025-12-31")
    rad_ist = rad_klima = w = None
    if S and K:
        mit = [t for t in tage if t in S and klima_mittel(K, t) is not None]          # Tage ohne Wetterdaten (z. B. heute/Zukunft) werden fuer den Wetterfaktor ausgelassen
        if mit:
            rad_ist = sum(S[t] for t in mit) / len(mit)
            rad_klima = statistics.mean(klima_mittel(K, t) for t in mit)
            w = rad_ist / rad_klima
    rf = rechnung_foerder().get("rechnung", {})                         # gebaute Modulzahl aus der Rechnung (kWp / Wp je Modul), sonst 22 (Annahme)
    gebaut = round(rf["kwp"] * 1000 / ga["modul_wp"]) if rf.get("kwp") and ga.get("modul_wp") else 22
    skal = gebaut / ga["module"]
    out = {"csv": csv_pfad, "stand_csv": stand_zeit(csv_pfad), "von": a["datum"].isoformat(), "bis": b["datum"].isoformat(), "tage": len(tage), "zeilen": len(rows),
           "real_kwh": real, "real_pro_tag": real / len(tage), "gat_roh_kwh": gat_roh, "gat_roh_pro_tag": gat_roh / len(tage), "rad_ist": rad_ist, "rad_klima": rad_klima, "wetterfaktor": w,
           "skal_22": skal, "gebaut": gebaut, "gat_jahr": ga["jahr_kwh"], "live": fronius_jetzt() if live else None, "herk_wetter": herkS, "herk_klima": herkK, "quote_roh": real / gat_roh, "pv_start": a["pv_kwh"]}
    if w:
        e21 = gat_roh * w
        out.update(gat_wetter_21=e21, gat_wetter_22=e21 * skal, quote_21=real / e21, quote_22=real / (e21 * skal), jahr_21=ga["jahr_kwh"] * real / e21, jahr_22=ga["jahr_kwh"] * skal * real / (e21 * skal))
    return out, None


def cmd_ertrag(opt):
    pfad = opt.get("csv") or os.environ.get("MGD_STROM_TAGE_CSV") or CSV_STANDARD
    try:
        o, fehler = ertrag_vergleich(pfad, live=opt.get("live", False))
    except OSError as e:
        return "Zaehlerdatei nicht lesbar: %s (%s)" % (type(e).__name__, pfad), {}
    if fehler:
        return "ERTRAG-VERGLEICH nicht moeglich: " + fehler, {}
    ga = gat()
    L = ["ERTRAG ECHT vs. GAT (frisch gerechnet %s)" % jetzt(),
         "ECHT (Quelle %s, Dateistand %s; kumulative Fronius-Zaehler, vom pv-tagebuch mitgeschrieben, KEIN geeichter Zaehler): %s bis %s = %d Tage (Zaehlerdifferenz, %d Zeilen), PV %.1f kWh = %.2f kWh/Tag%s." % (
             o["csv"], o["stand_csv"], o["von"], o["bis"], o["tage"], o["zeilen"], o["real_kwh"], o["real_pro_tag"], " (fehlende Tageszeilen stoeren die Differenz nicht)" if o["tage"] > o["zeilen"] - 1 else "")]
    if o["live"]:
        L.append("  Fronius jetzt (%s): " % o["live"].get("zeit", "?") + ("nicht erreichbar (%s)" % o["live"]["fehler"] if "fehler" in o["live"] else
                                                                  "Lebenszaehler %.1f kWh (Datei bis %s: %.1f kWh), PV-Leistung jetzt %.0f W." % (o["live"]["e_total_kwh"], o["bis"], o["pv_start"] + o["real_kwh"], o["live"]["p_pv_w"])))
    L.append("GAT-PROGNOSE (Quelle %s; Monatswerte %s): Monatswert / Tage im Monat je Zeitraumstag = %.1f kWh gesamt = %.2f kWh/Tag (bei %.2f kWp, %d Module)." % (
        os.path.basename(ga["datei"]), ga["monate_methode"].split(";")[0], o["gat_roh_kwh"], o["gat_roh_pro_tag"], ga["kwp"], ga["module"]))
    if o["wetterfaktor"]:
        L.append("WETTER (Open-Meteo Archive, Graz %.2f/%.2f, Globalstrahlung; Zeitraum %s, Klima %s): Zeitraum %.2f MJ/m2/Tag, Klima 2011-2025 (gleiche Kalendertage +-7 Tage) %.2f -> Faktor %.3f. "
                 "Wetterkorrigierte GAT-Erwartung: %.1f kWh bei 21 Modulen, %.1f kWh bei %d Modulen (Skalierung %d/21 = %.3f; gebaut sind %d Module laut Rechnung)." % (
                     LAT, LON, o["herk_wetter"], o["herk_klima"], o["rad_ist"], o["rad_klima"], o["wetterfaktor"], o["gat_wetter_21"], o["gat_wetter_22"], o["gebaut"], o["gebaut"], o["skal_22"], o["gebaut"]))
        L.append("QUOTE Echt/GAT: %.0f %% (gegen die 21-Module-Rechnung), %.0f %% (gegen 22 Module); ohne Wetterkorrektur %.0f %%." % (o["quote_21"] * 100, o["quote_22"] * 100, o["quote_roh"] * 100))
        L.append("HOCHRECHNUNG aufs Jahr ueber den GAT-MONATSVERLAUF (nicht Dezember x 12), Annahme: die Quote gilt ganzjaehrig: GAT-Jahr %.0f kWh (21 Module) x Quote %.0f %% = %.0f kWh/Jahr; "
                 "gleiche Rechnung fuer die gebaute Anlage mit 22 Modulen: GAT-Jahr x 22/21 = %.0f kWh x Quote %.0f %% = %.0f kWh/Jahr (beides dasselbe Ergebnis, weil sich die Skalierung aufhebt). "
                 "Gegenueber der GAT-Prognose (%.0f kWh bei 21, %.0f kWh bei 22 Modulen) fehlen damit %.0f %%." % (
                     o["gat_jahr"], o["quote_21"] * 100, o["jahr_21"], o["gat_jahr"] * o["skal_22"], o["quote_22"] * 100, o["jahr_22"], o["gat_jahr"], o["gat_jahr"] * o["skal_22"], (1 - o["quote_22"]) * 100))
    else:
        L.append("WETTER nicht verfuegbar (%s / %s) -> nur Rohvergleich: Echt/GAT %.0f %%." % (o["herk_wetter"], o["herk_klima"], o["quote_roh"] * 100))
    if o["wetterfaktor"]:
        L.insert(1, "KURZANTWORT: Echt %.1f kWh in %d Tagen (%s bis %s) = %.1f kWh/Tag; GAT erwartet im selben Zeitraum wetterkorrigiert %.1f kWh (21 Module) bzw. %.1f kWh (22 Module, gebaut) -> Quote %.0f %% bzw. %.0f %%; "
                     "Hochrechnung aufs Jahr ca. %.0f kWh/Jahr gegen GAT-Prognose %.0f kWh (21 Module) bzw. %.0f kWh (22 Module) -- Annahme Quote ganzjaehrig, Stichprobe nur %d Tage im Winter (unsicher)." % (
                         o["real_kwh"], o["tage"], o["von"], o["bis"], o["real_pro_tag"], o["gat_wetter_21"], o["gat_wetter_22"], o["quote_21"] * 100, o["quote_22"] * 100,
                         o["jahr_22"], o["gat_jahr"], o["gat_jahr"] * o["skal_22"], o["tage"]))
    if o["gebaut"] != 22:
        L.append("HINWEIS: laut Rechnung sind %d Module gebaut (nicht 22): die Texte oben mit '22 Module' meinen diese gebaute Anlage (Skalierung %d/%d)." % (o["gebaut"], o["gebaut"], ga["module"]))
    L.append("EINSCHRAENKUNGEN (ehrlich): nur %d Tage Stichprobe mitten im Winter (Sonnenstand tief, Verschattung im Dezember groesser als der GAT-Jahresmittelwert %.0f %%, Schnee/Nebel moeglich), "
             "der Zaehler ist ein Mitschreiber, die Quote kann im Sommer ganz anders sein; Tagesgrenzen +-1 Tag, weil die Zeilen zu verschiedener Uhrzeit entstanden sein koennen. "
             "Zahlen aendern sich mit jedem neuen Tag in der Zaehlerdatei." % (o["tage"], ga["abschattung_pct"]))
    return "\n".join(L), o


# ---------------------------------------------------------------- Spot
ANBIETER_STANDARD = {
    "smartENERGY": {"aufschlag_ct": 1.2, "grund_eur_monat": 2.49, "quelle": "Angabe aus dem Auftrag 19.12.2026 (Website JS-gerendert: mit mgd-web read gegenpruefen)"},
    "Verbund V-Strom SPOT": {"aufschlag_ct": 1.4, "grund_eur_monat": 3.99, "quelle": "Angabe aus dem Auftrag 19.12.2026 (mit mgd-web read gegenpruefen)"},
    "aWATTar HOURLY": {"aufschlag_ct": 1.5, "grund_eur_monat": 4.79, "quelle": "https://www.awattar.at/tariffs/hourly"},
}


def anbieter_pruefen():
    """aWATTar live von der Website (statische Seite); die anderen stehen mit Quelle/Datum als Konfiguration"""
    a = {k: dict(v) for k, v in ANBIETER_STANDARD.items()}
    h, herk = web("https://www.awattar.at/tariffs/hourly", "awattar_hourly.html", ttl_h=12)
    if h:
        t = text_aus_html(h)
        m1 = re.search(r"Beschaffungskomponente von ([\d,]+) Cent/kWh", t)
        m2 = re.search(r"Grundgebühr .*?Netto Brutto monatlich ([\d,]+) Euro/Monat", t)
        if m1:
            a["aWATTar HOURLY"]["aufschlag_ct"] = zahl(m1.group(1))
        if m2:
            a["aWATTar HOURLY"]["grund_eur_monat"] = zahl(m2.group(1))
        a["aWATTar HOURLY"]["quelle"] = "https://www.awattar.at/tariffs/hourly (%s)" % herk
    return a


def spot_preise(von, bis):
    """({stundenstart_ms: EUR/MWh}, herkunft) fuer [von,bis), monatsweise von awattar"""
    out, herk = {}, []
    d = von
    while d < bis:
        nxt = min((d.replace(day=28) + dt.timedelta(days=4)).replace(day=1), bis)
        s = int(dt.datetime(d.year, d.month, d.day, tzinfo=dt.timezone.utc).timestamp() * 1000) - 2 * 3600 * 1000
        e = int(dt.datetime(nxt.year, nxt.month, nxt.day, tzinfo=dt.timezone.utc).timestamp() * 1000) + 2 * 3600 * 1000
        h, hk = web("https://api.awattar.at/v1/marketdata?start=%d&end=%d" % (s, e), "awattar_%s_%s.json" % (d, nxt), ttl_h=(24 * 365 if nxt < dt.date.today().replace(day=1) else 3))
        if not h:
            return None, hk
        herk.append(hk.split(" ")[0])
        out.update({x["start_timestamp"]: x["marketprice"] for x in json.loads(h)["data"]})
        d = nxt
    return out, "api.awattar.at/v1/marketdata (" + ", ".join(sorted(set(herk))) + ")"


def wetter_stunden(von, bis, neigung=35, azimut=51):
    """({(datum, stunde): W/m2}, herkunft): Strahlung auf die geneigte Flaeche (Open-Meteo Archive; Azimut 0 = Sueden, + = Westen: SW 231 Grad = +51)"""
    url = ("https://archive-api.open-meteo.com/v1/archive?latitude=%s&longitude=%s&start_date=%s&end_date=%s&hourly=global_tilted_irradiance&tilt=%d&azimuth=%d&timezone=Europe%%2FVienna" % (
        LAT, LON, von, bis, neigung, azimut))
    h, herk = web(url, "om_gti_%s_%s.json" % (von, bis), ttl_h=24 * 30)
    if not h:
        return None, herk
    j = json.loads(h)["hourly"]
    return {(dt.datetime.fromisoformat(t).date(), dt.datetime.fromisoformat(t).hour): (g or 0.0) for t, g in zip(j["time"], j["global_tilted_irradiance"])}, "Open-Meteo Archive (" + herk + ")"


# Lastmodell wie die Modellrechnung zusatzakku-simulation/sim2.py (ANNAHME): Grundlast 3000 + Warmwasser 1000 kWh gleichmaessig, Heizung 4000 kWh nach Heizgradtagen
HEIZ = {1: .20, 2: .16, 3: .12, 4: .06, 5: .01, 6: 0, 7: 0, 8: 0, 9: .01, 10: .07, 11: .15, 12: .22}
G_FORM = [.5, .4, .4, .4, .4, .6, 1., 1.3, 1., .8, .8, .9, 1., .9, .8, .8, 1., 1.4, 1.8, 1.8, 1.6, 1.3, 1., .7]
W_FORM = [1.2, 1.2, 1.2, 1.2, 1.3, 1.4, 1.3, 1.1, 1., .9, .8, .8, .8, .8, .8, .9, 1., 1., 1., 1., 1., 1., 1.1, 1.1]


def simulation_stunden(tage, gti, pv_jahr, last_jahr=8000.0, akku_kwh=15.0, eta=0.95, p_max=10.0):
    """Stundensimulation PV + Last + ein Akku (laedt aus Ueberschuss, entlaedt bei Bedarf) -> [(datum, stunde, einsp_kwh, bezug_kwh)]"""
    fg, fw = sum(G_FORM), sum(W_FORM)
    je_monat = {}
    for d in tage:
        je_monat[d.month] = je_monat.get(d.month, 0) + 1
    pv_roh = [gti.get((d, h), 0.0) for d in tage for h in range(24)]
    k_pv = pv_jahr / (sum(pv_roh) * 365 / len(tage)) if sum(pv_roh) else 0.0
    last = [3000 / 365 * G_FORM[h] / fg + (1000 / 365 + 4000 * HEIZ[d.month] / (je_monat[d.month] * 365 / len(tage) * 12 / 12 if False else 1) / 1) * 0 for d in tage for h in range(24)]
    # Heizung: Monatsanteil der 4000 kWh, gleichmaessig auf die Tage des Monats (ganze Kalendermonate)
    last = []
    for d in tage:
        n = TAGE_IM_MONAT[d.month - 1]
        for h in range(24):
            last.append(3000 / 365 * G_FORM[h] / fg + 1000 / 365 * W_FORM[h] / fw + 4000 * HEIZ[d.month] / n * W_FORM[h] / fw)
    k_l = last_jahr / (sum(last) * 365 / len(tage))
    soc, res, i = 0.0, [], 0
    for d in tage:
        for h in range(24):
            pv, l = pv_roh[i] * k_pv, last[i] * k_l
            i += 1
            ue = pv - l
            if ue >= 0:
                r = min(ue, (akku_kwh - soc) / eta, p_max)
                soc += r * eta
                res.append((d, h, ue - r, 0.0))
            else:
                bd = -ue
                r = min(bd, soc * eta, p_max)
                soc -= r / eta
                res.append((d, h, 0.0, bd - r))
    return res


def stunden_mittel(spot):
    """Spotwerte auf lokale Stunden mitteln -> {(datum, stunde): ct/kWh netto} (MEZ, Sommerzeit-Verschiebung 1 h vernachlaessigt)"""
    acc = {}
    for ms, p in spot.items():
        t = dt.datetime.fromtimestamp(ms / 1000.0, dt.timezone.utc).astimezone(dt.timezone(dt.timedelta(hours=1)))
        acc.setdefault((t.date(), t.hour), []).append(p / 10.0)
    return {k: sum(x) / len(x) for k, x in acc.items()}


def zwoelf_monate():
    """die letzten 12 vollen Kalendermonate: (erster Tag, Tag nach dem Ende)"""
    ende = dt.date.today().replace(day=1)
    y, m = ende.year - 1, ende.month
    return dt.date(y, m, 1), ende


def spot_rechnen(v, op, ga, aufschlag_ct=1.2, verschleiss_ct=0.0, lade_kw=5.0, eta=0.9, n_h=3, von=None, bis=None, abschlag_einsp_ct=0.0):
    von, bis = (von, bis) if von else zwoelf_monate()
    sp, herk = spot_preise(von, bis)
    if sp is None:
        return None, "Spotpreise nicht lesbar: %s" % herk
    st = stunden_mittel(sp)
    tage = [d for d in (von + dt.timedelta(days=i) for i in range((bis - von).days)) if all((d, h) in st for h in range(24))]
    if not tage:
        return None, "keine vollstaendigen Spottage"
    skal = 365.0 / len(tage)
    nz = netz_ct(v)
    res = {"von": von.isoformat(), "bis": (bis - dt.timedelta(days=1)).isoformat(), "tage": len(tage), "herk_spot": herk}
    gew = 0.0
    for d in tage:                                                       # (A) Netzladung
        pr = sorted(st[(d, h)] for h in range(24))
        kosten = sum((p + aufschlag_ct + nz) * UST for p in pr[:n_h]) * lade_kw / 100
        eingel = n_h * lade_kw
        erloes = sum(pr[-n_h:]) * (eingel * eta / n_h) / 100
        gew += max(erloes - kosten - eingel * verschleiss_ct / 100, 0.0)
    res["netzladung_eur_jahr"] = gew * skal
    gti, hw = wetter_stunden(von.isoformat(), (bis - dt.timedelta(days=1)).isoformat())
    if gti is None:
        return None, "Wetterdaten nicht lesbar: " + hw
    res["herk_wetter"] = hw
    sim = simulation_stunden(tage, gti, ga["jahr_kwh"])
    mo = op.get("monate", {})
    mittel = sum(mo.values()) / len(mo) if mo else 0.0
    spot_monat = {}
    for d in tage:
        spot_monat.setdefault((d.year, d.month), []).extend(st[(d, h)] for h in range(24))

    def oemag_ct(d):                                                     # unveroeffentlichter Monat: Spotmittel des Monats (Annahme)
        if d.year == op.get("jahr") and d.month in mo:
            return mo[d.month]
        x = spot_monat.get((d.year, d.month))
        return sum(x) / len(x) if x else mittel
    ae = abschlag_einsp_ct
    oem = roh = neg = 0.0
    for d, h, e, b in sim:
        p = st[(d, h)]
        oem += e * oemag_ct(d) / 100
        roh += e * (p - ae) / 100
        neg += e * max(p - ae, 0.0) / 100 if p > 0 else 0.0
    tag_h = {}
    for d, h, e, b in sim:
        tag_h.setdefault(d, []).append((h, e))
    voll = 0.0
    for d in tage:                                                       # bis n_h*lade_kw*eta kWh/Tag in die n_h besten Stunden schieben
        hs = tag_h[d]
        tag_exp = sum(e for _, e in hs)
        s = min(n_h * lade_kw * eta, tag_exp)
        top = sorted((st[(d, h)] for h in range(24)), reverse=True)[:n_h]
        rest = tag_exp - s
        voll += sum(top) / n_h * s / 100 + (sum(e * max(st[(d, h)] - ae, 0.0) for h, e in hs) * (rest / tag_exp) / 100 if tag_exp > 0 else 0.0)
    exp_kwh = sum(x[2] for x in sim) * skal
    res.update(export_kwh=exp_kwh, import_kwh=sum(x[3] for x in sim) * skal, oemag_eur=oem * skal, spot_roh_eur=roh * skal, spot_nur_neg_eur=neg * skal, spot_verschoben_eur=voll * skal)
    res["spot_real_eur"] = res["spot_nur_neg_eur"] + 0.5 * (res["spot_verschoben_eur"] - res["spot_nur_neg_eur"])
    bez = sum(b * (st[(d, h)] + aufschlag_ct + nz) * UST / 100 for d, h, e, b in sim if b > 0)
    res["bezug_spot_eur"] = bez * skal
    return res, None


def cmd_spot(opt):
    v, op, ga = verbund(), oemag_preise(), gat()
    if "fehler" in v or "fehler" in ga:
        return "Quelle fehlt: %s" % (v.get("fehler") or ga.get("fehler")), {}
    an = anbieter_pruefen()
    erg = {}
    for ver in (0.0, 4.0):
        r, fehler = spot_rechnen(v, op, ga, aufschlag_ct=1.2, verschleiss_ct=ver)
        if fehler:
            return "SPOT nicht moeglich: " + fehler, {}
        erg[ver] = r
    r0, r4 = erg[0.0], erg[4.0]
    L = ["SPOT vs VERBUND+OEMAG (frisch gerechnet %s)" % jetzt(),
         "DATEN: stuendliche EPEX-Preise %s, %s bis %s, %d volle Tage; PV-Profil aus echtem Wetter: %s (35 Grad, SW)." % (r0["herk_spot"], r0["von"], r0["bis"], r0["tage"], r0["herk_wetter"]),
         "SPOT-ANBIETER (Aufschlag auf Spot netto, Grundpreis netto): " + "; ".join("%s +%.2f ct, %.2f EUR/Monat [%s]" % (k, x["aufschlag_ct"], x["grund_eur_monat"], x["quelle"]) for k, x in an.items()),
         "(A) NETZLADUNG (3 billigste Stunden laden mit 5 kW, 3 teuerste verkaufen, Wirkungsgrad 0,9, Zukauf = (Spot + 1,2 ct Aufschlag + %.3f ct Netz/Verlust/Abgabe) x 1,2): Gewinn %.0f EUR/Jahr bei Verschleiss 0 ct/kWh, "
         "%.0f EUR/Jahr bei 4 ct/kWh (nur Tage mit Gewinn, auf 365 Tage hochgerechnet)." % (netz_ct(v), r0["netzladung_eur_jahr"], r4["netzladung_eur_jahr"]),
         "(B) EINSPEISUNG (Stundenmodell: Export %.0f kWh, Bezug %.0f kWh im Jahr; PV %.0f kWh nach GAT, Haushalt 8.000 kWh, Akku 15 kWh): OeMAG-Monatspreise %.0f EUR | Spot roh (negative Preise kosten) %.0f EUR | "
         "Spot ohne negative Stunden (Abregeln) %.0f EUR | Spot mit Verschiebung bis 15 kWh/Tag in die 3 besten Stunden (optimistisch) %.0f EUR | realistisch (halbe Verschiebung) %.0f EUR." % (
             r0["export_kwh"], r0["import_kwh"], ga["jahr_kwh"], r0["oemag_eur"], r0["spot_roh_eur"], r0["spot_nur_neg_eur"], r0["spot_verschoben_eur"], r0["spot_real_eur"])]
    d_lo, d_hi = r0["spot_nur_neg_eur"] - r0["oemag_eur"], r0["spot_real_eur"] - r0["oemag_eur"]
    best_lo, best_hi = max(d_lo, r4["netzladung_eur_jahr"]), max(d_hi, r0["netzladung_eur_jahr"])
    L.append("   (A) und (B) nutzen denselben Akku, nicht addieren: Einspeiseseite Spot minus OeMAG %+.0f bis %+.0f EUR/Jahr, Netzladung allein %.0f bis %.0f EUR/Jahr -> bester Einzelweg %+.0f bis %+.0f EUR/Jahr." % (
        d_lo, d_hi, r4["netzladung_eur_jahr"], r0["netzladung_eur_jahr"], best_lo, best_hi))
    soz = arbeitskosten(v, r0["import_kwh"], True, v["arbeitspreis"] * 100)
    norm = arbeitskosten(v, r0["import_kwh"], False, 0)
    spot_b = r0["bezug_spot_eur"]
    grund = an["smartENERGY"]["grund_eur_monat"] * 12 * UST
    L.append("(C) BEZUGSSEITE (gleiche %.0f kWh Netzbezug, Arbeitskosten brutto ohne Fixkosten): Spot stundengewichtet %.0f EUR (%.1f ct/kWh) | Verbund mit Sozialtarif %.0f EUR (%.1f ct) | Verbund ohne Sozialtarif %.0f EUR (%.1f ct); "
             "dazu Grundpreis Spot z. B. %.0f EUR/Jahr brutto (smartENERGY) gegen 0 EUR im Sozialtarif." % (
                 r0["import_kwh"], spot_b, spot_b / r0["import_kwh"] * 100, soz, soz / r0["import_kwh"] * 100, norm, norm / r0["import_kwh"] * 100, grund))
    mehr_soz, mehr_norm = spot_b - soz + grund, spot_b - norm + grund - v["grundpreis"] * 12 * UST
    L.append("(D) FAZIT: Vorteil durch KI-Einspeisung/Netzladung %+.0f bis %+.0f EUR/Jahr (Modell, Unsicherheit mindestens +-100 EUR). Dem steht die Bezugsseite gegenueber: dieselben %.0f kWh kosten im Spot-Tarif "
             "%+.0f EUR/Jahr mehr als bei Verbund MIT Sozialtarif (inkl. Grundpreis-Unterschied) bzw. %+.0f EUR mehr als bei Verbund OHNE Sozialtarif. Gesamtergebnis Spot+KI gegen Verbund+OeMAG: "
             "mit dem heutigen Sozialtarif beim Verbund %+.0f bis %+.0f EUR/Jahr (Spot schlechter), gegen Verbund ohne Sozialtarif %+.0f bis %+.0f EUR/Jahr. Nur wenn ein Spot-Anbieter den Sozialtarif (6 ct im Kontingent, kein Grundpreis) "
             "ebenfalls gewaehrt, bleibt der Vorteil von %+.0f bis %+.0f EUR/Jahr -- das ist offen." % (
                 best_lo, best_hi, r0["import_kwh"], mehr_soz, mehr_norm, best_lo - mehr_soz, best_hi - mehr_soz, best_lo - mehr_norm, best_hi - mehr_norm, best_lo, best_hi))
    L.insert(1, "KURZANTWORT: Spot-Tarif mit KI-Netzladung/Einspeisung bringt auf der Erzeugungsseite %+.0f bis %+.0f EUR/Jahr gegenueber OeMAG (Netzladung allein %.0f-%.0f EUR; nicht addierbar, derselbe Akku). "
                "Aber: der Netzbezug (%.0f kWh) kostet im Spot-Tarif %.0f EUR statt %.0f EUR mit Sozialtarif -> Gesamt gegen Verbund+OeMAG %+.0f bis %+.0f EUR/Jahr, solange der Sozialtarif beim Spot-Anbieter nicht gilt; "
                "gilt er auch dort (OFFENE FRAGE, ungeklaert), bleiben %+.0f bis %+.0f EUR/Jahr. Modell, Unsicherheit +-100 EUR." % (
                    best_lo, best_hi, r4["netzladung_eur_jahr"], r0["netzladung_eur_jahr"], r0["import_kwh"], spot_b, soz, best_lo - mehr_soz, best_hi - mehr_soz, best_lo, best_hi))
    bil_v = soz - r0["oemag_eur"]
    bil_lo, bil_hi = spot_b - (r0["oemag_eur"] + best_hi), spot_b - (r0["oemag_eur"] + best_lo)
    L.insert(2, "BILANZ pro Jahr (Netzbezug minus Einspeiseerloes, ohne Fixkosten): Verbund+OeMAG mit Sozialtarif %.0f - %.0f = %.0f EUR; Spot+KI (Sozialtarif beim Spot-Anbieter angenommen NICHT vorhanden) %.0f - (%.0f + %.0f..%.0f) = %.0f bis %.0f EUR, "
                "dazu Spot-Grundpreis %.0f EUR/Jahr (Verbund im Sozialtarif 0) -> Spot teurer um %.0f bis %.0f EUR/Jahr (Modell, +-100 EUR)." % (
                    soz, r0["oemag_eur"], bil_v, spot_b, r0["oemag_eur"], best_lo, best_hi, bil_lo, bil_hi, grund, bil_lo + grund - bil_v, bil_hi + grund - bil_v))
    L.append("OFFEN (nicht geraten): Gilt der Sozialtarif (par. 36 ElWG) bei einem Spot-Anbieter? Jahres- vs. Monatsabrechnung (Kontingent aliquot je Abrechnungszeitraum), Rueckname des Grundpreises und Referenzwertbezug "
             "beim Spot-Tarif sind beim Anbieter zu klaeren. Kein Tarifwechsel, keine Vertragsaktion: nur Rechnung.")
    L.append("ANNAHMEN: PV-Profil = echtes Wetter der letzten 12 Monate auf GAT-Jahresertrag skaliert; Lastprofil wie Modellrechnung (Grundlast/Warmwasser/Heizung angenommen); OeMAG fuer noch nicht veroeffentlichte Monate = "
             "Spotmittel des Monats; Sommerzeit-Verschiebung um 1 h vernachlaessigt; Einspeisung zum Spot ohne Abschlag (manche Anbieter ziehen 0,2-1 ct ab); Spot-Anbieterdaten siehe Quellen.")
    return "\n".join(L), {"r0": r0, "r4": r4}


# ---------------------------------------------------------------- Ersparnis eines Tages (gemessen)
def live_zaehler():
    """aktuelle kumulative Zaehler direkt vom Fronius (nur lesen), gleiche Quelle wie pv-tagebuch -> dict wie eine CSV-Zeile oder {'fehler'}"""
    try:
        with urllib.request.urlopen("http://%s/api/components/readable" % FRONIUS, timeout=10) as r:
            d = json.load(r)["Body"]["Data"]
        c = next(v["channels"] for k, v in d.items() if k.startswith("Fronius_Inverter"))
        m = next(v["channels"] for k, v in d.items() if k.startswith("Fronius_SmartMeter"))
        b = next(v["channels"] for k, v in d.items() if k.startswith("Fronius_Storage"))
        kwh = lambda ws: ws / 3.6e6
        return {"datum": dt.date.today(), "zeit": jetzt(), "pv_kwh": kwh(c["PV_ENERGYACTIVE_ACTIVE_SUM_01_U64"] + c["PV_ENERGYACTIVE_ACTIVE_SUM_02_U64"]),
                "einspeisung_kwh": m["SMARTMETER_ENERGYACTIVE_PRODUCED_SUM_F64"] / 1000, "netzbezug_kwh": m["SMARTMETER_ENERGYACTIVE_CONSUMED_SUM_F64"] / 1000,
                "akku_geladen_kwh": kwh(b["BAT_ENERGYACTIVE_LIFETIME_CHARGED_F64"]), "akku_entladen_kwh": kwh(b["BAT_ENERGYACTIVE_LIFETIME_DISCHARGED_F64"])}
    except Exception as e:  # noqa: BLE001
        return {"fehler": type(e).__name__}


def tages_diff(rows, tag, live=None):
    """Werte des Kalendertags `tag` als Differenz der Zaehlerstaende (Ende Vortag -> Ende `tag`; fuer heute: Fronius jetzt). Gibt (diff, notiz) oder (None, grund)"""
    by = {r["datum"]: r for r in rows}
    ende = live if (tag == dt.date.today() and live and "fehler" not in live) else by.get(tag)
    if ende is None:
        return None, "kein Zaehlerstand fuer %s (Zeile fehlt in der Zaehlerdatei)" % tag
    vor = [r for r in rows if r["datum"] < tag]
    if not vor:
        return None, "kein frueherer Zaehlerstand vor %s" % tag
    start = vor[-1]
    luecke = (tag - start["datum"]).days
    d = {c: ende[c] - start[c] for c in COLS}
    d.update(von=start["datum"], bis=tag, tage=luecke, teil=(ende is live))
    d["haus_kwh"] = d["pv_kwh"] + d["netzbezug_kwh"] + d["akku_entladen_kwh"] - d["einspeisung_kwh"] - d["akku_geladen_kwh"]
    wt = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
    fehlt = [start["datum"] + dt.timedelta(days=i) for i in range(1, luecke)]
    return d, ("Luecke: fuer %s fehlt die Zeile in der Zaehlerdatei, die Differenz gilt deshalb fuer %d Tage (%s bis %s)" % (
        ", ".join("%s %s" % (wt[x.weekday()], x) for x in fehlt), luecke, start["datum"], tag)) if luecke > 1 else ""


def cmd_ersparnis(opt):
    pfad = opt.get("csv") or os.environ.get("MGD_STROM_TAGE_CSV") or CSV_STANDARD
    wann = opt.get("tag") or "heute"
    heute = dt.date.today()
    tag = heute if wann == "heute" else (heute - dt.timedelta(days=1) if wann == "gestern" else dt.date.fromisoformat(wann))
    try:
        rows = lade_csv(pfad)
    except OSError as e:
        return "Zaehlerdatei nicht lesbar: %s (%s)" % (type(e).__name__, pfad), {}
    live = live_zaehler() if tag == heute else None
    d, notiz = tages_diff(rows, tag, live)
    if d is None:
        return "ERSPARNIS %s nicht berechenbar: %s. Vorhandene Tage in %s: %s." % (tag, notiz, pfad, ", ".join(r["datum"].isoformat() for r in rows[-8:])), {}
    v, op = verbund(), oemag_preise()
    if "fehler" in v:
        return v["fehler"], {}
    bp = bezug_preise(v)
    ep = op["monate"][max(op["monate"])] if op.get("monate") else 0.0
    ep_monat = max(op["monate"]) if op.get("monate") else 0
    direkt = max(d["pv_kwh"] - d["einspeisung_kwh"] - d["akku_geladen_kwh"], 0.0)
    L = ["ERSPARNIS %s durch PV und Akku (GEMESSENE Zaehler, Preise sind Annahmen; frisch gerechnet %s)" % (tag, jetzt())]
    quelle = ("Quelle: Fronius-Zaehler live %s minus Zaehlerstand %s aus %s" % (live["zeit"], d["von"], pfad)) if d["teil"] else ("Quelle: Zaehlerdatei %s (Differenz %s -> %s)" % (pfad, d["von"], d["bis"]))
    L.append("MESSWERTE (%s%s): PV %.1f kWh, Einspeisung %.1f, Netzbezug %.1f, Akku geladen %.1f, Akku entladen %.1f, Haus (berechnet) %.1f kWh." % (
        quelle, "; Tag noch nicht zu Ende, Teilstand" if d["teil"] else "", d["pv_kwh"], d["einspeisung_kwh"], d["netzbezug_kwh"], d["akku_geladen_kwh"], d["akku_entladen_kwh"], d["haus_kwh"]))
    if notiz:
        L.append("HINWEIS: " + notiz)
    erg = {"mess": d}
    kurz = []
    for name, bz in (("mit Sozialtarif (Kontingent noch nicht ausgeschoepft: vermiedener Zukauf %.2f ct/kWh brutto)" % bp["sozial"], bp["sozial"]),
                     ("ohne Sozialtarif / Kontingent ausgeschoepft (vermiedener Zukauf %.2f ct/kWh brutto)" % bp["normal"], bp["normal"])):
        pv_eur = (direkt * bz + (d["einspeisung_kwh"] + d["akku_geladen_kwh"]) * ep) / 100
        ak_eur = (d["akku_entladen_kwh"] * bz - d["akku_geladen_kwh"] * ep) / 100
        L.append("  %s: PV (ohne Akku gerechnet) %.2f EUR = %.1f kWh direkt verbraucht x %.2f ct + %.1f kWh Einspeisung (inkl. der Akku-Ladung) x %.2f ct; Akku zusaetzlich %+.2f EUR = %.1f kWh entladen x %.2f ct - %.1f kWh geladen x %.2f ct; zusammen %.2f EUR." % (
            name, pv_eur, direkt, bz, d["einspeisung_kwh"] + d["akku_geladen_kwh"], ep, ak_eur, d["akku_entladen_kwh"], bz, d["akku_geladen_kwh"], ep, pv_eur + ak_eur))
        kurz.append((pv_eur, ak_eur))
        erg["mit_soz" if bz == bp["sozial"] else "ohne_soz"] = {"pv_eur": pv_eur, "akku_eur": ak_eur}
    L.insert(1, "KURZANTWORT %s: PV spart ca. %.2f-%.2f EUR, der Akku zusaetzlich ca. %.2f-%.2f EUR (zusammen %.2f-%.2f EUR); je nach Sozialtarif-Annahme (Spanne), Einspeisung mit %.3f ct/kWh (OeMAG %s, letzter veroeffentlichter Monat, Annahme fuer den aktuellen Monat)%s%s." % (
        tag, kurz[0][0], kurz[1][0], kurz[0][1], kurz[1][1], kurz[0][0] + kurz[0][1], kurz[1][0] + kurz[1][1], ep, MON[ep_monat - 1] if ep_monat else "?", " -- Teilstand bis jetzt" if d["teil"] else "",
        (" -- ACHTUNG: gilt fuer %d Tage (%s bis %s), weil die Vortageszeile in der Zaehlerdatei fehlt" % (d["tage"], d["von"], d["bis"])) if d["tage"] > 1 else ""))
    L.insert(1, "PV-ERTRAG %s (kWh, gemessen): %.1f kWh%s%s -- das ist die Antwort auf 'kWh PV-Ertrag heute/gestern'; Haus %.1f kWh, Netzbezug %.1f kWh." % (
        tag, d["pv_kwh"], " (Teilstand bis jetzt, Tag laeuft noch)" if d["teil"] else "",
        (", ACHTUNG: Summe fuer %d Tage (%s bis %s), Tageszeile fehlt" % (d["tage"], d["von"], d["bis"])) if d["tage"] > 1 else "", d["haus_kwh"], d["netzbezug_kwh"]))
    L.append("Annahmen: Akku-Ladung stammt aus PV (Netzladung ist abgeschaltet); Akku-Ersparnis = entladene kWh x vermiedener Zukaufpreis minus geladene kWh x entgangene Einspeiseverguetung (Wirkungsgradverlust steckt in der Differenz); "
             "Fixkosten bleiben gleich; OeMAG brutto = netto.")
    return "\n".join(L), erg


# ---------------------------------------------------------------- Zusammenfassung / CLI
def cmd_zusammenfassung(opt):
    t1, _ = cmd_tarif(opt)
    t2, _ = cmd_ertrag(opt)
    return t1 + "\n\n" + t2 + "\n\nSpot-Frage: `strom spot` (rechnet 1-2 Minuten beim ersten Mal). Vertragsquellen im Detail: `strom vertraege`.", {}


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 2
    cmd, opt, it = argv[0], {}, iter(argv[1:])
    for a in it:
        if a == "--csv":
            opt["csv"] = next(it, None)
        elif a == "--json":
            opt["json"] = True
        elif a == "--live":
            opt["live"] = True
        elif a == "--tag":
            opt["tag"] = next(it, "heute")
    f = {"vertraege": cmd_vertraege, "tarif": cmd_tarif, "ertrag-vergleich": cmd_ertrag, "ertrag": cmd_ertrag, "spot": cmd_spot, "ersparnis": cmd_ersparnis, "zusammenfassung": cmd_zusammenfassung}.get(cmd)
    if not f:
        print("unbekannter Befehl %s\n%s" % (cmd, __doc__))
        return 2
    text, daten = f(opt)
    print(json.dumps(daten, ensure_ascii=False, default=str, indent=1) if opt.get("json") else text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
