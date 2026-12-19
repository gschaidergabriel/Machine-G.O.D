#!/usr/bin/env python3
"""mgd_zeitraffer: Zeitraffer-Video aus den SD-Aufnahmen der Kameras (Machine God, Gast; nur Python-Standardbibliothek + ffmpeg).

Aufruf (alles in einem):  python3 /opt/mgd/mgd_zeitraffer.py lauf --tag 2026-12-10 [--von 07:30 --bis 15:45]
Einzelschritte:           abtasten <kamera> --tag T | klassifizieren --tag T | bauen --tag T | pruefen <datei>   (Ablage nur innerhalb von `lauf`)
Siehe /opt/mgd/knowledge/zeitraffer.md (Anleitung fuer Machine God).

Regeln im Code:
  * Kamerazugang nur aus der Datei kamera.json (ref -> URL); URL/Passwort werden nie ausgegeben, nie geloggt.
  * Genau EIN Anmeldeversuch: bei 401 sofort Abbruch und Sperrdatei (SPERRE) -> danach laeuft nichts mehr, bis Andreas sie loescht.
  * Nur lesen (RTSP-Wiedergabe der SD-Karte, nur Video, kein Ton hin, kein Schwenken, kein Licht).
  * Bilder bleiben im Gast (Arbeitsordner); nach aussen gehen nur Sprechertext (rein) und das fertige Video (raus) ueber die Dateibruecke.
  * Tor-Kamera: nur Bilder mit Blick aufs Dach (Referenz-Signaturen, ohne Cloud, ohne Modell).
  * Keine Gesichter hervorheben, keine Kennzeichen lesbar (Tor-Bild wird bewusst weich), keine Personennamen (Monteure = "das GAT-Team").
"""
import argparse, base64, datetime as dt, json, math, os, random, re, struct, subprocess, sys, time, urllib.parse, urllib.request, wave

HOME = os.environ.get("MGD_ZR_HOME") or os.path.expanduser("~")
ZUGANG = os.environ.get("MGD_ZR_ZUGANG") or os.path.join(HOME, ".secret", "kamera.json")
ARBEIT = os.environ.get("MGD_ZR_ARBEIT") or os.path.join(HOME, "workspace", "zeitraffer")
SPERRE = os.path.join(ARBEIT, "SPERRE")
BRUECKE = os.environ.get("MGD_ZR_BRUECKE") or "http://10.0.2.100:8870"
REFS = os.environ.get("MGD_ZR_REFS") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "zeitraffer", "dach_refs.json")
FONT = next((f for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                         "/usr/share/fonts/truetype/msttcorefonts/Arial.ttf") if os.path.exists(f)), "")
KAM = {"garten": "kamera-31", "tor": "kamera-112"}
SR = 22050
FPS = 24


class Abbruch(SystemExit):
    pass


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


# ---------------------------------------------------------------- Kamera (Abtasten)
def zugang_basis(ref):
    d = json.load(open(ZUGANG))
    u = d[ref]
    u = u if isinstance(u, str) else u.get("url", "")
    p = urllib.parse.urlsplit(u)
    if not p.username:
        raise Abbruch("kein Zugang fuer %s" % ref)
    return "rtsp://%s@%s:%s" % (p.netloc.rsplit("@", 1)[0], p.hostname, p.port or 554)


def maske(s):
    return re.sub(r"rtsp://[^\s'\"]+", "rtsp://***", s)


def playback_url(basis, t, sek=4):
    f = lambda x: x.strftime("%Y_%m_%d_%H_%M_%S")
    return "%s/cam/playback?channel=1&subtype=0&starttime=%s&endtime=%s" % (basis, f(t), f(t + dt.timedelta(seconds=sek)))


def holt_bild(basis, t, ziel, breite=960, nr=10):
    """ein Einzelbild aus dem Fenster [t, t+4 s] (nach ~10 Bildern ist es sauber) -> Dateigroesse oder 0; 401 -> Abbruch"""
    url = playback_url(basis, t)
    for sel in ("select=eq(n\\,%d)" % nr, "select=eq(n\\,3)", "null"):
        vf = ("%s," % sel if sel != "null" else "") + "scale=%d:-2" % breite
        try:
            r = subprocess.run(["ffmpeg", "-v", "error", "-rtsp_transport", "tcp", "-allowed_media_types", "video", "-i", url, "-an",
                                "-vf", vf, "-frames:v", "1", "-q:v", "4", "-y", ziel], capture_output=True, text=True, timeout=45)
        except subprocess.TimeoutExpired:
            return 0
        err = maske(r.stderr)
        if "401" in err or "Unauthorized" in err:
            os.makedirs(ARBEIT, exist_ok=True)
            open(SPERRE, "w").write("401 am %s - Zugang nicht mehr versuchen, Andreas muss pruefen\n" % time.strftime("%F %T"))
            raise Abbruch("SPERRE: Kamera meldet 401 (Anmeldung abgelehnt). Kein zweiter Versuch.")
        if r.returncode == 0 and os.path.exists(ziel) and os.path.getsize(ziel) > 3000:
            return os.path.getsize(ziel)
        if "404" in err or "Not Found" in err:
            return 0      # keine Aufnahme in diesem Fenster
    return 0


def abtasten(kam, tag, von, bis, schritt, aus=None):
    if os.path.exists(SPERRE):
        raise Abbruch("Sperrdatei %s vorhanden: nicht erneut anmelden (siehe Inhalt)" % SPERRE)
    ref = KAM.get(kam, kam)
    name = {v: k for k, v in KAM.items()}.get(ref, ref)
    basis = zugang_basis(ref)
    aus = aus or os.path.join(ARBEIT, tag, name)
    os.makedirs(aus, exist_ok=True)
    d0 = dt.datetime.strptime(tag, "%Y-%m-%d")
    t = d0 + dt.timedelta(hours=int(von[:2]), minutes=int(von[3:5]))
    ende = d0 + dt.timedelta(hours=int(bis[:2]), minutes=int(bis[3:5]))
    breite = 640 if name == "tor" else 960
    n = ok = leer = 0
    while t <= ende:
        f = os.path.join(aus, t.strftime("%H%M%S") + ".jpg")
        n += 1
        if os.path.exists(f) and os.path.getsize(f) > 3000:
            ok += 1
        elif os.path.exists(f + ".leer"):
            leer += 1
        elif holt_bild(basis, t, f, breite):
            ok += 1
        else:
            open(f + ".leer", "w").close()
            leer += 1
        if n % 50 == 0:
            log("%s: %d Fenster, %d Bilder, %d leer" % (name, n, ok, leer))
        t += dt.timedelta(seconds=schritt)
    log("%s fertig: %d Fenster, %d Bilder, %d leer" % (name, n, ok, leer))
    return ok


# ---------------------------------------------------------------- Bildmerkmale (nur ffmpeg + Python)
def signatur(jpg, w=32, h=18):
    """normierte Grau-Signatur (Mittel 0, Streuung 1) als Liste, oder None"""
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", jpg, "-vf", "scale=%d:%d:flags=area,format=gray" % (w, h), "-f", "rawvideo", "-"],
                       capture_output=True, timeout=30)
    b = r.stdout
    if len(b) != w * h:
        return None
    m = sum(b) / len(b)
    sd = math.sqrt(sum((x - m) ** 2 for x in b) / len(b)) or 1.0
    return [round((x - m) / sd, 3) for x in b]


def unterschied(a, b):
    return sum((x - y) ** 2 for x, y in zip(a, b)) / len(a)


def untere_helligkeit(jpg):
    """mittlere Helligkeit 0..255 der unteren Bildhaelfte (Schnee-Naeherung)"""
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", jpg, "-vf", "crop=iw:ih/2:0:ih/2,scale=16:8,format=gray", "-f", "rawvideo", "-"],
                       capture_output=True, timeout=30)
    return sum(r.stdout) / len(r.stdout) if r.stdout else 0.0


def klassifiziere_sig(sig, refs, schwelle=0.9):
    d_dach = min(unterschied(sig, s) for s in refs["dach"])
    d_nicht = min(unterschied(sig, s) for s in refs["nicht"]) if refs.get("nicht") else 9.0
    return ("dach" if d_dach < d_nicht and d_dach < schwelle else "nicht"), d_dach, d_nicht


def glaetten(labels, k=2):
    """Median-Filter ueber 2k+1 Nachbarn (Einzelausreisser entfernen)"""
    out = []
    for i in range(len(labels)):
        w = labels[max(0, i - k): i + k + 1]
        out.append("dach" if sum(1 for x in w if x == "dach") * 2 > len(w) else "nicht")
    return out


def klassifizieren(tag):
    refs = json.load(open(REFS))
    tdir = os.path.join(ARBEIT, tag, "tor")
    files = sorted(f for f in os.listdir(tdir) if f.endswith(".jpg"))
    roh = []
    for f in files:
        s = signatur(os.path.join(tdir, f))
        roh.append(klassifiziere_sig(s, refs)[0] if s else "nicht")
    lab = glaetten(roh)
    erg = {f[:-4]: l for f, l in zip(files, lab)}
    json.dump(erg, open(os.path.join(ARBEIT, tag, "tor_dach.json"), "w"), indent=0)
    log("Tor: %d Bilder, davon Dach sichtbar: %d" % (len(files), sum(1 for x in lab if x == "dach")))
    return erg


# ---------------------------------------------------------------- Ton: selbst synthetisiert (keine fremde Musik)
def midi_hz(n):
    return 440.0 * 2 ** ((n - 69) / 12.0)


def note(buf, start, dauer, hz, vol, form="square"):
    n0, n = int(start * SR), int(dauer * SR)
    for i in range(n):
        if n0 + i >= len(buf):
            break
        ph = (hz * i / SR) % 1.0
        v = (1.0 if ph < 0.5 else -1.0) if form == "square" else (4 * abs(ph - 0.5) - 1.0)
        a = min(1.0, i / (0.01 * SR)) * max(0.0, 1.0 - i / n) ** 1.5
        buf[n0 + i] += v * a * vol


def musik(dauer):
    """heiterer Marsch im Zeitraffer-Stil (C-Dur), Looplaenge 16 Schlaege, mit Ein-/Ausblendung -> Liste float"""
    buf = [0.0] * int(dauer * SR)
    b = 60.0 / 126.0
    mel = [72, 76, 79, 76, 72, 76, 79, 84, 83, 79, 77, 79, 76, 74, 72, 67,
           72, 76, 79, 76, 72, 76, 79, 84, 83, 81, 79, 77, 76, 74, 72, 72]
    bass = [48, 55, 48, 55, 53, 60, 53, 60, 55, 62, 55, 62, 48, 55, 48, 48]
    t, rnd = 0.0, random.Random(7)
    while t < dauer:
        for i, nn in enumerate(mel):
            note(buf, t + i * b / 2, b / 2 * 0.85, midi_hz(nn), 0.16, "square")
        for i, nn in enumerate(bass):
            note(buf, t + i * b, b * 0.6, midi_hz(nn), 0.30, "tri")
            note(buf, t + i * b + b / 2, b * 0.3, midi_hz(nn + 12), 0.10, "tri")
        for i in range(32):                                                       # Besen-Hi-Hat
            n0 = int((t + i * b / 2) * SR)
            for k in range(int(0.03 * SR)):
                if n0 + k < len(buf):
                    buf[n0 + k] += (rnd.random() * 2 - 1) * 0.05 * (1 - k / (0.03 * SR)) * (1.4 if i % 2 else 0.8)
        t += 16 * b
    fi, fo = int(1.5 * SR), int(2.5 * SR)
    for i in range(min(fi, len(buf))):
        buf[i] *= i / fi
    for i in range(min(fo, len(buf))):
        buf[len(buf) - 1 - i] *= i / fo
    return buf


def sfx(buf, t, art):
    n0 = int(t * SR)
    rnd = random.Random(int(t * 1000))
    if art == "pling":
        for i in range(int(0.45 * SR)):
            if 0 <= n0 + i < len(buf):
                x = i / SR
                buf[n0 + i] += (math.sin(2 * math.pi * 1318.5 * x) + 0.4 * math.sin(2 * math.pi * 2637 * x)) * math.exp(-7 * x) * 0.22
    else:                                                                          # whoosh: gefiltertes Rauschen, Anstieg+Abfall
        n, lp = int(0.6 * SR), 0.0
        for i in range(n):
            if 0 <= n0 + i < len(buf):
                x = i / n
                lp += (rnd.random() * 2 - 1 - lp) * (0.05 + 0.5 * x)
                buf[n0 + i] += lp * math.sin(math.pi * x) ** 2 * 0.55


def schreibe_wav(buf, pfad, norm=0.9):
    m = max(1e-9, max(abs(x) for x in buf))
    g = norm / m if m > norm else 1.0
    with wave.open(pfad, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1, min(1, x * g)) * 32767)) for x in buf))


def sprecher(text, pfad, tempo=None):
    """Text -> WAV ueber die Dateibruecke (Host, piper, lokal). Nur Text geht hinaus."""
    body = json.dumps({"text": text, "tempo": tempo}).encode()
    req = urllib.request.Request(BRUECKE + "/zeitraffer/tts", data=body, headers={"X-MGD": "1", "Content-Type": "application/json"})
    r = json.load(urllib.request.urlopen(req, timeout=180))
    if not r.get("ok"):
        raise Abbruch("Sprecher fehlgeschlagen: %s" % r.get("reason"))
    open(pfad, "wb").write(base64.b64decode(r["b64"]))
    return wav_dauer(pfad)


def wav_dauer(p):
    with wave.open(p) as w:
        return w.getnframes() / float(w.getframerate())


# ---------------------------------------------------------------- Zeitplan / Dramaturgie
def hms(name):
    return int(name[:2]) * 3600 + int(name[2:4]) * 60 + int(name[4:6])


def lese_bilder(tag):
    g = sorted(f[:-4] for f in os.listdir(os.path.join(ARBEIT, tag, "garten")) if f.endswith(".jpg"))
    tor = {}
    try:
        tor = json.load(open(os.path.join(ARBEIT, tag, "tor_dach.json")))
    except OSError:
        pass
    return g, tor


def bewegung(tag, namen):
    """Bewegungsmass je Bild (Unterschied zur Vorgaengersignatur), geglaettet, 0..1"""
    sig = [signatur(os.path.join(ARBEIT, tag, "garten", n + ".jpg"), 48, 27) for n in namen]
    m = [0.0]
    for a, b in zip(sig, sig[1:]):
        m.append(unterschied(a, b) if a and b else 0.0)
    gl = [sum(m[max(0, i - 2): i + 3]) / len(m[max(0, i - 2): i + 3]) for i in range(len(m))]
    hi = sorted(gl)[int(len(gl) * 0.95)] or 1.0
    return [min(1.0, x / hi) for x in gl]


def zeitplan(mot, ziel_sek):
    """Ausgabebilder je Quellbild (Fehlerdiffusion, 0 = Bild ueberspringen): ruhige Phasen schnell, Aktion langsam"""
    w = [0.45 + 1.9 * m for m in mot]
    summe = sum(w)
    tot = ziel_sek * FPS
    cum, vor, out = 0.0, 0, []
    for x in w:
        cum += x * tot / summe
        c = int(round(cum))
        out.append(c - vor)
        vor = c
    return out


def beats(namen, mot, tor, schnee):
    """Textbausteine mit Quellzeit-Anker: (index, einblendung, sprechtext). Freundlich, nie hoehnisch, keine Namen."""
    L = []
    n = len(namen)
    L.append((0, "Der Transporter rollt an", "Halb acht am Morgen. Der Transporter vom G-A-T-Team fährt vor, und das Dach ahnt noch nichts."))
    if schnee:
        L.append((min(n - 1, 6), "Schnee? Egal!", "Ein bisschen Schnee? Für Solarleute ist das nur zusätzliche Dekoration."))
    first_dach = next((i for i, nm in enumerate(namen) if tor.get(nm) == "dach"), None)
    if first_dach is not None and first_dach > 8:
        L.append((first_dach, "Das Dach in Stereo", "Jetzt schaut auch die zweite Kamera aufs Dach. Leiter hoch, Leiter runter, Modul um Modul."))
    best, bi = 9e9, None
    for i, nm in enumerate(namen):
        if 11 * 3600 + 1800 <= hms(nm) <= 13 * 3600 + 1800 and i + 24 < n:
            s = sum(mot[i:i + 24])
            if s < best:
                best, bi = s, i
    if bi is not None:
        L.append((bi, "Mittagspause", "Mittagspause. Auch Montagehelden brauchen mal eine Suppe."))
    nach = [(sum(mot[i:i + 20]), i) for i, nm in enumerate(namen) if hms(nm) > 13 * 3600 + 2400 and i + 20 < n]
    if nach:
        L.append((max(nach)[1], "Jetzt geht's Schlag auf Schlag", "Am Nachmittag wird es flott: Mit Schwung kommen die letzten Module aufs Dach."))
    L.append((max(0, int(n * 0.9)), "Das Dach bekommt ein Kleid", "Und siehe da: Das Dach bekommt ein Kleid, glänzend und dunkelblau."))
    return sorted(L)


# ---------------------------------------------------------------- Bauen
def ff(args, **kw):
    r = subprocess.run(["ffmpeg", "-v", "error", "-y"] + args, capture_output=True, text=True, **kw)
    if r.returncode:
        raise Abbruch("ffmpeg: " + maske(r.stderr[-600:]))


def segmente(namen, cnt, tor, tag):
    """Folgen (mit_tor, [(name, ausgabebilder)]); zu kurzes Tor-Aufblitzen (< 2 s) wird weggelassen"""
    seg, cl = [], None
    for i, nm in enumerate(namen):
        if cnt[i] == 0:
            continue
        mit = tor.get(nm) == "dach" and os.path.exists(os.path.join(ARBEIT, tag, "tor", nm + ".jpg"))
        if cl is None or cl[0] != mit:
            cl = [mit, []]
            seg.append(cl)
        cl[1].append((nm, cnt[i]))
    seg2 = []
    for mit, lst in seg:
        if mit and sum(c for _, c in lst) / FPS < 2.0:
            mit = False
        if seg2 and seg2[-1][0] == mit:
            seg2[-1][1].extend(lst)
        else:
            seg2.append([mit, list(lst)])
    return seg2


def bauen(tag, ziel_sek):
    wd = os.path.join(ARBEIT, tag, "bau")
    os.makedirs(wd, exist_ok=True)
    namen, tor = lese_bilder(tag)
    if len(namen) < 20:
        raise Abbruch("zu wenige Garten-Bilder (%d)" % len(namen))
    mot = bewegung(tag, namen)
    intro, outro = 5.0, 5.0
    cnt = zeitplan(mot, ziel_sek - intro - outro)
    schnee = untere_helligkeit(os.path.join(ARBEIT, tag, "garten", namen[len(namen) // 8] + ".jpg")) > 120
    start, cur = [], intro
    for c in cnt:
        start.append(cur)
        cur += c / FPS
    seg2 = segmente(namen, cnt, tor, tag)
    teile = []
    for k, (mit, lst) in enumerate(seg2):
        def liste(kam, pfad):
            with open(pfad, "w") as f:
                last = None
                for nm, c in lst:
                    last = os.path.join(ARBEIT, tag, kam, nm + ".jpg")
                    f.write("file '%s'\nduration %.5f\n" % (last, c / FPS))
                f.write("file '%s'\n" % last)
        lg, lt, out = [os.path.join(wd, x) for x in ("s%02d_g.txt" % k, "s%02d_t.txt" % k, "s%02d.mp4" % k)]
        liste("garten", lg)
        enc = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p", "-r", str(FPS), "-an", out]
        bg = "color=c=0x16202c:s=1920x1080:r=%d" % FPS
        if mit:
            liste("tor", lt)
            fc = ("[0:v]scale=936:526,setsar=1[g];[1:v]scale=936:526:flags=bicubic,setsar=1[t];[2:v]format=yuv420p[b];"
                  "[b][g]overlay=20:250:shortest=1[x];[x][t]overlay=964:250:shortest=1,"
                  "drawtext=fontfile=%s:text='Garten':fontsize=34:fontcolor=white:x=24:y=788,"
                  "drawtext=fontfile=%s:text='Tor (Blick aufs Dach)':fontsize=34:fontcolor=white:x=968:y=788[v]") % (FONT, FONT)
            ff(["-f", "concat", "-safe", "0", "-i", lg, "-f", "concat", "-safe", "0", "-i", lt, "-f", "lavfi", "-i", bg, "-filter_complex", fc, "-map", "[v]"] + enc)
        else:
            fc = "[0:v]scale=1440:810,setsar=1[g];[1:v]format=yuv420p[b];[b][g]overlay=240:120:shortest=1[v]"
            ff(["-f", "concat", "-safe", "0", "-i", lg, "-f", "lavfi", "-i", bg, "-filter_complex", fc, "-map", "[v]"] + enc)
        teile.append(out)

    def karte(pfad, zeilen, sek):
        fl = []
        for i, (txt, gr, y) in enumerate(zeilen):
            tf = pfad + ".%d.txt" % i
            open(tf, "w", encoding="utf-8").write(txt)
            fl.append("drawtext=fontfile=%s:textfile=%s:fontsize=%d:fontcolor=white:x=(w-text_w)/2:y=%d" % (FONT, tf, gr, y))
        vf = ",".join(fl) + ",fade=t=in:st=0:d=0.6,fade=t=out:st=%.2f:d=0.6" % (sek - 0.6)
        ff(["-f", "lavfi", "-i", "color=c=0x16202c:s=1920x1080:r=%d:d=%.2f" % (FPS, sek), "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
            "-pix_fmt", "yuv420p", "-r", str(FPS), pfad])
    d0 = dt.datetime.strptime(tag, "%Y-%m-%d")
    monate = ["", "Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]
    datum = "%d. %s %d" % (d0.day, monate[d0.month], d0.year)
    karte(os.path.join(wd, "intro.mp4"), [("Das Dach bekommt ein Kleid", 84, 400), ("PV-Montage am %s – ein Tag in %d Sekunden" % (datum, int(ziel_sek)), 40, 540),
                                          ("Zeitraffer von Machine God", 30, 620)], intro)
    karte(os.path.join(wd, "outro.mp4"), [("Fertig! Danke ans GAT-Team", 72, 410), ("Ab jetzt kommt der Strom von oben.", 42, 540), ("Gemacht von Machine God", 30, 640)], outro)
    liste = os.path.join(wd, "alle.txt")
    with open(liste, "w") as f:
        for p in [os.path.join(wd, "intro.mp4")] + teile + [os.path.join(wd, "outro.mp4")]:
            f.write("file '%s'\n" % p)
    video_roh = os.path.join(wd, "roh.mp4")
    ff(["-f", "concat", "-safe", "0", "-i", liste, "-c", "copy", video_roh])
    gesamt = intro + sum(cnt) / FPS + outro
    bt = beats(namen, mot, tor, schnee)
    narr = [("intro", 0.8, "Ein ganzer Tag, ein ganzes Dach, und ein Team, das nicht trödelt. Zeitraffer, los!")]
    for i, (idx, ein, spr) in enumerate(bt):
        narr.append(("b%d" % i, start[idx] + 0.2, spr))
    narr.append(("outro", gesamt - 4.6, "Fertig! Danke ans G-A-T-Team. Ab jetzt kommt der Strom von oben."))
    mbuf = musik(gesamt)
    t_cut = intro
    for mit, lst in seg2:
        sfx(mbuf, max(0, t_cut - 0.1), "whoosh")
        t_cut += sum(c for _, c in lst) / FPS
    sfx(mbuf, gesamt - 5.3, "whoosh")
    capt, last_end, wavs = [], 0.0, []
    for key, t0, text in narr:
        p = os.path.join(wd, "sprech_%s.wav" % key)
        d = sprecher(text, p)
        t0 = max(t0, last_end + 0.6)
        if key != "outro" and t0 + d > gesamt - outro - 0.3:
            continue
        if t0 + d > gesamt - 0.5:
            continue
        last_end = t0 + d
        wavs.append((p, t0, d))
        if key.startswith("b"):
            capt.append((bt[int(key[1:])][1], t0, min(t0 + max(d, 2.8), t0 + 4.5, gesamt - outro - 0.2)))
            sfx(mbuf, t0 - 0.05, "pling")
    mus = os.path.join(wd, "musik.wav")
    schreibe_wav(mbuf, mus, 0.7)
    ins, fl, labs = ["-i", video_roh, "-i", mus], [], []
    for i, (p, t0, d) in enumerate(wavs):
        ins += ["-i", p]
        fl.append("[%d:a]adelay=%d|%d,volume=1.6[n%d]" % (i + 2, int(t0 * 1000), int(t0 * 1000), i))
        labs.append("[n%d]" % i)
    fl.append("%samix=inputs=%d:normalize=0:dropout_transition=0,apad[nb]" % ("".join(labs), len(labs)))
    fl.append("[nb]asplit=2[nb1][nb2]")
    fl.append("[1:a]volume=0.45[m];[m][nb1]sidechaincompress=threshold=0.02:ratio=9:attack=15:release=450[md]")
    fl.append("[md][nb2]amix=inputs=2:normalize=0:duration=first:dropout_transition=0,alimiter=limit=0.95[a]")
    mix = os.path.join(wd, "mix.wav")
    ff(ins + ["-filter_complex", ";".join(fl), "-map", "[a]", "-t", "%.2f" % gesamt, "-ar", "44100", mix])
    m = subprocess.run(["ffmpeg", "-hide_banner", "-i", mix, "-af", "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"], capture_output=True, text=True).stderr
    i0 = m.rindex("{")
    mj = json.loads(m[i0:m.index("}", i0) + 1])
    ln = ("loudnorm=I=-16:TP=-1.5:LRA=11:measured_I=%s:measured_TP=%s:measured_LRA=%s:measured_thresh=%s:offset=%s:linear=true"
          % (mj["input_i"], mj["input_tp"], mj["input_lra"], mj["input_thresh"], mj["target_offset"]))
    norm = os.path.join(wd, "mix_norm.wav")
    ff(["-i", mix, "-af", ln, "-ar", "44100", norm])
    fi = []
    for i, (ein, a_, b_) in enumerate(capt):
        tf = os.path.join(wd, "cap%d.txt" % i)
        open(tf, "w", encoding="utf-8").write(ein)
        fi.append("drawtext=fontfile=%s:textfile=%s:fontsize=62:fontcolor=white:x=(w-text_w)/2:y=h-190:box=1:boxcolor=0x101820@0.75:boxborderw=22:"
                  "enable='between(t,%.2f,%.2f)'" % (FONT, tf, a_, b_))
    fi.append("drawbox=x=0:y=1068:w=iw:h=12:color=0x303c4c:t=fill")
    vf = "[0:v]" + ",".join(fi) + "[vc];color=c=0xf5a623:s=1920x12:r=%d[bar];[vc][bar]overlay=x='-w+w*t/%.3f':y=1068:shortest=1[v]" % (FPS, gesamt)
    stumm = os.path.join(wd, "stumm.mp4")
    ff(["-i", video_roh, "-filter_complex", vf, "-map", "[v]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p", "-t", "%.2f" % gesamt, stumm])
    ziel = os.path.join(wd, "fertig.mp4")
    ff(["-i", stumm, "-i", norm, "-map", "0:v", "-map", "1:a", "-af", "apad", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "-shortest", ziel])
    return ziel


def pruefe(pfad):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_name,width,height,pix_fmt", "-of", "json", pfad], capture_output=True, text=True)
    info = json.loads(r.stdout)
    v = subprocess.run(["ffmpeg", "-hide_banner", "-i", pfad, "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True).stderr
    li = re.findall(r"I:\s+(-?[\d.]+) LUFS", v)
    pk = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", v)
    return {"info": info, "lufs": float(li[-1]) if li else None, "true_peak_dbfs": float(pk[-1]) if pk else None}


def ablegen(pfad, name):
    data = open(pfad, "rb").read()
    body = json.dumps({"name": name, "b64": base64.b64encode(data).decode()}).encode()
    req = urllib.request.Request(BRUECKE + "/zeitraffer/ablage", data=body, headers={"X-MGD": "1", "Content-Type": "application/json"})
    r = json.load(urllib.request.urlopen(req, timeout=300))
    if not r.get("ok"):
        raise Abbruch("Ablage fehlgeschlagen: %s" % r.get("reason"))
    return r


def lauf(a):
    if os.path.exists(SPERRE):
        raise Abbruch("Sperrdatei vorhanden: " + open(SPERRE).read().strip())
    os.makedirs(os.path.join(ARBEIT, a.tag), exist_ok=True)
    jetzt = time.strftime("%Y%m%d-%H%M%S")
    for alt in ("ergebnis.json", "bau"):            # Reste frueherer Laeufe weglegen (nicht loeschen): dieses Ergebnis muss aus DIESEM Lauf stammen
        pf = os.path.join(ARBEIT, a.tag, alt)
        if os.path.exists(pf):
            os.rename(pf, pf + ".vor-" + jetzt)
    log("LAUF START", jetzt, "- Bilder frueherer Laeufe werden wiederverwendet, fehlende neu abgetastet")
    procs = []
    for k in ("garten", "tor"):                       # je Kamera ein Prozess (eigene SD-Sitzung je Kamera), fortsetzbar
        lg = open(os.path.join(ARBEIT, a.tag, "abtasten_%s.log" % k), "a")
        procs.append((k, subprocess.Popen(["nice", "-n", "10", sys.executable, os.path.abspath(__file__), "abtasten", k, "--tag", a.tag, "--von", a.von,
                                           "--bis", a.bis, "--schritt", str(a.schritt)], stdout=lg, stderr=subprocess.STDOUT)))
    for k, p in procs:
        rc = p.wait()
        log("abtasten %s: Rueckgabe %d" % (k, rc))
        if rc:
            raise Abbruch("Abtasten %s fehlgeschlagen (siehe %s/abtasten_%s.log)" % (k, os.path.join(ARBEIT, a.tag), k))
    klassifizieren(a.tag)
    mp4 = bauen(a.tag, a.sekunden)
    p = pruefe(mp4)
    log("Pruefung:", json.dumps(p))
    r = ablegen(mp4, "PV-Montage_MG_%s.mp4" % time.strftime("%Y-%m-%d"))
    log("ABGELEGT:", r["path"], r["bytes"], "Bytes")
    json.dump({"pruefung": p, "ablage": r}, open(os.path.join(ARBEIT, a.tag, "ergebnis.json"), "w"), indent=1)


def starten(a):
    """startet `lauf` voellig abgeloest (eigene Sitzung, Log-Datei), kehrt sofort zurueck -> druckt PID und Logpfad"""
    os.makedirs(os.path.join(ARBEIT, a.tag), exist_ok=True)
    logp = os.path.join(ARBEIT, "lauf-%s-%s.log" % (a.tag, time.strftime("%H%M%S")))
    lg = open(logp, "a")
    p = subprocess.Popen([sys.executable, os.path.abspath(__file__), "lauf", "--tag", a.tag, "--von", a.von, "--bis", a.bis, "--schritt", str(a.schritt),
                          "--sekunden", str(a.sekunden)], stdin=subprocess.DEVNULL, stdout=lg, stderr=subprocess.STDOUT, start_new_session=True, close_fds=True)
    print("GESTARTET pid=%d log=%s" % (p.pid, logp), flush=True)


def main(argv):
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    for c in ("lauf", "starten", "abtasten", "klassifizieren", "bauen"):
        s = sp.add_parser(c)
        if c == "abtasten":
            s.add_argument("kamera")
        s.add_argument("--tag", required=True)
        s.add_argument("--von", default="07:30")
        s.add_argument("--bis", default="15:45")
        s.add_argument("--schritt", type=int, default=30)
        s.add_argument("--sekunden", type=int, default=75)
    s = sp.add_parser("pruefen"); s.add_argument("datei")
    a = ap.parse_args(argv)
    if a.cmd == "lauf":
        lauf(a)
    elif a.cmd == "starten":
        starten(a)
    elif a.cmd == "abtasten":
        abtasten(a.kamera, a.tag, a.von, a.bis, a.schritt)
    elif a.cmd == "klassifizieren":
        klassifizieren(a.tag)
    elif a.cmd == "bauen":
        print(bauen(a.tag, a.sekunden))
    elif a.cmd == "pruefen":
        print(json.dumps(pruefe(a.datei), indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
