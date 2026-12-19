"""absicht.py -- Schnittstelle fuer Machine God: nur ABSICHTEN in Worten, keine Winkel. Die Motorik (Regler/Netz) setzt sie in Pan/Tilt um.
Beispiele: "schau zu Andreas", "hoer zum Sprecher", "schau nach links", "such", "ruh dich aus", "verfolge Person 2", "schau geradeaus". -> Befehls-Dict fuer befehle.ausfuehren."""
import re
import unicodedata


def _n(t):
    t = unicodedata.normalize("NFKD", str(t).lower()).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", t.replace("ae", "a").replace("oe", "o").replace("ue", "u")).strip(" .!?")


def parse(text):
    t = _n(text)
    sek = 40.0
    m = re.search(r"(\d+)\s*(s|sek)", t)
    if m:
        sek = float(m.group(1))
    if re.search(r"\b(bildschirm\w*|schirm\w*|video\w*|film\w*)\b", t) and re.search(r"(schau|sieh|guck|blick|ansehen)", t):
        return {"cmd": "sperre", "wert": "video"}
    if t in ("such", "suche", "such mal", "suche mal", "such dich um", "schau dich um"):
        return {"cmd": "suchen"}
    if re.search(r"\b(ruh|ruhe|entspann|schlaf|pause)", t):
        return {"cmd": "ruhe", "sekunden": 30}
    if re.search(r"(sprecher|wer spricht|wer redet|hor.*zu)", t) and not re.search(r"zu (andreas|person)", t):
        return {"cmd": "schau", "ziel": "zu sprecher"}
    m = re.search(r"(verfolg\w*|folg\w*|schau\w*|sieh\w*|blick\w*|such\w*|find\w*)\s+(?:zu |zum |nach |auf |dich )?(?:person )?(?:unbekannt )?(.+)", t)
    for w, z in (("links", "links"), ("rechts", "rechts"), ("oben", "oben"), ("unten", "unten"), ("geradeaus", "mitte"), ("mitte", "mitte")):
        if re.search(r"\b" + w + r"\b", t):
            return {"cmd": "schau", "ziel": z, "sekunden": sek}
    if m:
        wer = m.group(2).strip()
        wer = re.sub(r"\b(dich|bitte|mal|jetzt)\b", "", wer).strip()
        if wer in ("", "um", "dich um", "herum", "umher"):
            return {"cmd": "folgen"}
        if wer.isdigit():
            return {"cmd": "schau", "ziel": "zu Person unbekannt %s" % wer}
        return {"cmd": "schau", "ziel": "zu %s" % wer}
    if re.search(r"\b(folgen|folge|tracke|verfolge)\b", t):
        return {"cmd": "folgen"}
    if re.search(r"\b(stopp|halt|stop|still)\b", t):
        return {"cmd": "stopp"}
    return None
