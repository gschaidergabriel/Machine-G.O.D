"""absicht.py -- Schnittstelle fuer Machine God: nur ABSICHTEN in Worten, keine Winkel. Die Motorik (Regler/Netz) setzt sie in Pan/Tilt um.
Beispiele: "schau zu Andreas", "hoer zum Sprecher", "schau nach links", "such", "ruh dich aus", "verfolge Person 2", "schau geradeaus". -> Befehls-Dict fuer befehle.ausfuehren.
Seit der Stimm-Runde auch: "nicke" / "ja" -> nicken, "schuettle den Kopf" / "nein" -> schuetteln, "mach Winken" -> gelernte Bewegung,
"lerne Bewegung Winken: links 10, rechts 10, dann nicken", "vergiss die Bewegung Winken", "sag: Guten Abend" -> sprechen, "pruef deine Stimme" -> Selbstpruefung."""
import re
import unicodedata


def _n(t):
    t = unicodedata.normalize("NFKD", str(t).lower()).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", t.replace("ae", "a").replace("oe", "o").replace("ue", "u")).strip(" .!?")


def parse_koerper_und_stimme(text, t):
    """Gesten, Lernen, Sprechen, Stimmpruefung (vor den Blick-Absichten, weil 'sag: schau mal' sonst ein Blickbefehl wuerde)"""
    import gesten
    m = re.match(r"\s*(?:sag|sage|sprich|sprech|antworte)\s*[:,]\s*(.+)$", str(text).strip(), flags=re.I | re.S)
    if m:
        return {"cmd": "sprich", "text": m.group(1).strip()}
    d = gesten.definition_erkennen(text)
    if d:
        return {"cmd": "bewegung", "wert": "lerne", "name": d[0], "koerper": d[1]}
    v = gesten.vergessen_erkennen(text)
    if v:
        return {"cmd": "bewegung", "wert": "vergiss", "name": v}
    if re.search(r"(pruf\w*|teste?|check\w*|kalibrier\w*)\s+(deine |die |mal deine |mal die )?(stimme|lautsprecher|boxen)", t) or re.search(r"\bstimm(test|probe|prufung)\b", t):
        return {"cmd": "stimme", "wert": "pruefen"}
    if re.fullmatch(r"(bitte |mal |kurz |jetzt )*(ja|nick|nicke|nicken|nick mal|nicke mal|stimm zu|stimme zu|bejahe)( bitte| mal| kurz| jetzt)*", t):
        return {"cmd": "bewegung", "wert": "nicken"}
    if re.fullmatch(r"(bitte |mal |kurz |jetzt )*(nein|schuttle?|schuttel|schutteln|kopfschutteln|verneine?)( den kopf| mit dem kopf)?( bitte| mal| kurz| jetzt)*", t) or re.fullmatch(r"(bitte |mal )*schuttle?\w* (mal |bitte )?(den |deinen )?kopf( bitte| mal)*", t):
        return {"cmd": "bewegung", "wert": "schuetteln"}
    if re.match(r"(?:bitte |mal |kurz )*zeig", t) and parse_objekt(t) is not None:
        return None                                        # "zeig mir die Tastatur" ist ein Objektblick, keine Geste (parse() nimmt ihn)
    m = re.fullmatch(r"(?:mach|zeig|zeige|fuhr\w* aus|spiel|spiele)\s+(?:mal |bitte |kurz )*(?:die |eine )?(?:bewegung |geste )?([a-z0-9_ ]{2,40}?)(?: aus| vor)?(?: bitte| mal)*", t)
    if m and m.group(1).strip() not in ("weiter", "das", "es", "nichts"):
        return {"cmd": "bewegung", "wert": m.group(1).strip()}
    return None


FUELL = r"(?:mal |bitte |kurz |doch |jetzt |noch )*"
OBJEKT_RX = (
    re.compile(r"^(?:bitte |mal |kurz )*(?:schau|guck|blick|sieh|seh|richte dich|dreh dich|wende dich)\w*\s+" + FUELL + r"(?:auf|zu|zur|zum|nach)\s+(.+?)\s*$"),
    re.compile(r"^(?:bitte |mal |kurz )*(?:sieh|schau|guck|seh)\w*\s+dir\s+" + FUELL + r"(.+?)\s+(?:an|mal an|genauer an)\s*$"),
    re.compile(r"^(?:bitte |mal |kurz )*zeig\w*\s+(?:mir\s+)?" + FUELL + r"(.+?)\s*$"),
    re.compile(r"^(?:bitte |mal |kurz )*(?:wo ist|wo liegt|wo steht|find|finde|such|suche)\s+" + FUELL + r"(.+?)\s*$"),
)


def parse_objekt(t):
    """Objekt-Absicht ("schau auf die Tasse", "sieh dir das Buch an", "zeig mir die Tastatur", "such die Flasche") -> {"cmd": "objekt", "name", "klasse"} oder None.
    None, wenn das Genannte keine bekannte Objektklasse ist (Personen, Richtungen, Bildschirm laufen weiter ueber die bisherigen Absichten)."""
    import objekte as OB
    for rx in OBJEKT_RX:
        m = rx.match(t)
        if not m:
            continue
        name = re.sub(r"\b(bitte|mal|kurz|doch|jetzt|an|dort|da|hier)\b", " ", m.group(1)).strip(" ,")
        k = OB.klasse(name)
        if k is not None:
            return {"cmd": "objekt", "name": OB.deutsch(k), "klasse": k}
    return None


def parse(text):
    t = _n(text)
    r = parse_koerper_und_stimme(text, t)
    if r is not None:
        return r
    sek = 40.0
    m = re.search(r"(\d+)\s*(s|sek)", t)
    if m:
        sek = float(m.group(1))
    if re.search(r"\b(bildschirm\w*|schirm\w*|video\w*|film\w*)\b", t) and re.search(r"(schau|sieh|guck|blick|ansehen)", t):
        return {"cmd": "sperre", "wert": "video"}
    if t in ("such", "suche", "such mal", "suche mal", "such dich um", "schau dich um"):
        return {"cmd": "suchen"}
    r = parse_objekt(t)
    if r is not None:
        return r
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
