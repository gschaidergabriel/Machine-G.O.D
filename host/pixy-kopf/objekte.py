"""objekte.py -- Objektblick des PIXY-Kopfes: ein in Worten genanntes Ding ("schau auf die Tasse") im Kamerabild finden und den Kopf darauf richten.
Erkenner: yolov8n.onnx (80 COCO-Klassen) ueber onnxruntime, 1 Thread, Eingabe 640 (das vorhandene Modell hat feste Eingabegroesse), nur auf verkleinerten
Bildern (Breite 640), die der Retina-Sichtdienst dem Kopf auf Wunsch zuspielt (RAM, 0600-Socket im Laufzeitverzeichnis des Kopfes). Der Erkenner laeuft NUR,
solange ein Objektwunsch aktiv ist (60 s wie die Blick-Absichten von Machine God), hoechstens 3 Bilder/s. Es wird nie ein Bild gespeichert oder weitergegeben;
nach aussen gehen Klassennamen, Kaesten und Zahlen. Reine Logik testbar ohne Modell (nachbereiten, ziel_fuer, Objektblick)."""
import collections
import json
import os
import re
import threading
import time
import unicodedata

MODELL = os.environ.get("PIXY_OBJEKTE_ONNX") or os.path.expanduser("~/.local/share/retina/models/yolov8n.onnx")
MODELL_ALT = os.path.expanduser("~/.zero-hostagent/retina/_weights_local/yolov8n.onnx")
EINGABE = 640
SCHWELLE = 0.30
IOU_NMS = 0.45
HALTEN_S = 60.0                 # wie blickwille.MG_HALTEN_S
MIN_ABSTAND_S = 0.33            # hoechstens 3 Erkennungen je Sekunde
GESEHEN_S = 10.0                # so lange zaehlt ein gesehenes Objekt fuer die Wahrnehmungszeile
KLEBRIG = 1.6                   # Vorsprung des bisherigen Ziels bei mehreren gleichen Objekten (wie beim Gesichtsziel)

COCO = ["person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat", "traffic light", "fire hydrant", "stop sign", "parking meter",
        "bench", "bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe", "backpack", "umbrella", "handbag", "tie", "suitcase",
        "frisbee", "skis", "snowboard", "sports ball", "kite", "baseball bat", "baseball glove", "skateboard", "surfboard", "tennis racket", "bottle",
        "wine glass", "cup", "fork", "knife", "spoon", "bowl", "banana", "apple", "sandwich", "orange", "broccoli", "carrot", "hot dog", "pizza", "donut",
        "cake", "chair", "couch", "potted plant", "bed", "dining table", "toilet", "tv", "laptop", "mouse", "remote", "keyboard", "cell phone", "microwave",
        "oven", "toaster", "sink", "refrigerator", "book", "clock", "vase", "scissors", "teddy bear", "hair drier", "toothbrush"]

DEUTSCH = {"person": "Person", "bicycle": "Fahrrad", "car": "Auto", "motorcycle": "Motorrad", "airplane": "Flugzeug", "bus": "Bus", "train": "Zug", "truck": "Lkw",
           "boat": "Boot", "traffic light": "Ampel", "fire hydrant": "Hydrant", "stop sign": "Stoppschild", "parking meter": "Parkuhr", "bench": "Bank", "bird": "Vogel",
           "cat": "Katze", "dog": "Hund", "horse": "Pferd", "sheep": "Schaf", "cow": "Kuh", "elephant": "Elefant", "bear": "Bär", "zebra": "Zebra", "giraffe": "Giraffe",
           "backpack": "Rucksack", "umbrella": "Regenschirm", "handbag": "Handtasche", "tie": "Krawatte", "suitcase": "Koffer", "frisbee": "Frisbee", "skis": "Ski",
           "snowboard": "Snowboard", "sports ball": "Ball", "kite": "Drachen", "baseball bat": "Baseballschläger", "baseball glove": "Baseballhandschuh",
           "skateboard": "Skateboard", "surfboard": "Surfbrett", "tennis racket": "Tennisschläger", "bottle": "Flasche", "wine glass": "Weinglas", "cup": "Tasse",
           "fork": "Gabel", "knife": "Messer", "spoon": "Löffel", "bowl": "Schüssel", "banana": "Banane", "apple": "Apfel", "sandwich": "Sandwich", "orange": "Orange",
           "broccoli": "Brokkoli", "carrot": "Karotte", "hot dog": "Hotdog", "pizza": "Pizza", "donut": "Donut", "cake": "Kuchen", "chair": "Stuhl", "couch": "Sofa",
           "potted plant": "Pflanze", "bed": "Bett", "dining table": "Tisch", "toilet": "Toilette", "tv": "Bildschirm", "laptop": "Laptop", "mouse": "Maus",
           "remote": "Fernbedienung", "keyboard": "Tastatur", "cell phone": "Handy", "microwave": "Mikrowelle", "oven": "Ofen", "toaster": "Toaster", "sink": "Spüle",
           "refrigerator": "Kühlschrank", "book": "Buch", "clock": "Uhr", "vase": "Vase", "scissors": "Schere", "teddy bear": "Teddy", "hair drier": "Föhn",
           "toothbrush": "Zahnbürste"}

# weitere Woerter (normalisiert: klein, ohne Umlaute/ae-oe-ue) -> COCO-Klasse
SYNONYME = {"becher": "cup", "kaffeetasse": "cup", "teetasse": "cup", "haferl": "cup", "mug": "cup", "glas": "wine glass", "trinkglas": "wine glass",
            "telefon": "cell phone", "smartphone": "cell phone", "iphone": "cell phone", "mobiltelefon": "cell phone", "handy": "cell phone", "phone": "cell phone",
            "rechner": "laptop", "notebook": "laptop", "computer": "laptop", "macbook": "laptop", "monitor": "tv", "fernseher": "tv", "bildschirm": "tv", "display": "tv",
            "blume": "potted plant", "topfpflanze": "potted plant", "blumentopf": "potted plant", "pflanze": "potted plant", "zimmerpflanze": "potted plant",
            "sessel": "chair", "stuhl": "chair", "hocker": "chair", "burostuhl": "chair", "sofa": "couch", "couch": "couch", "tisch": "dining table",
            "schreibtisch": "dining table", "esstisch": "dining table", "fernbedienung": "remote", "rucksack": "backpack", "tasche": "handbag", "handtasche": "handbag",
            "koffer": "suitcase", "krawatte": "tie", "regenschirm": "umbrella", "teddy": "teddy bear", "teddybar": "teddy bear", "kuscheltier": "teddy bear",
            "zahnburste": "toothbrush", "fohn": "hair drier", "haartrockner": "hair drier", "mikrowelle": "microwave", "ofen": "oven", "backofen": "oven",
            "toaster": "toaster", "spule": "sink", "waschbecken": "sink", "kuhlschrank": "refrigerator", "buch": "book", "heft": "book", "uhr": "clock", "wanduhr": "clock",
            "wecker": "clock", "vase": "vase", "schere": "scissors", "hund": "dog", "katze": "cat", "vogel": "bird", "pferd": "horse", "schaf": "sheep", "kuh": "cow",
            "elefant": "elephant", "bar": "bear", "zebra": "zebra", "giraffe": "giraffe", "auto": "car", "wagen": "car", "pkw": "car", "fahrrad": "bicycle", "rad": "bicycle",
            "motorrad": "motorcycle", "bus": "bus", "zug": "train", "bahn": "train", "lkw": "truck", "laster": "truck", "lastwagen": "truck", "boot": "boat", "schiff": "boat",
            "flugzeug": "airplane", "flieger": "airplane", "ampel": "traffic light", "hydrant": "fire hydrant", "stoppschild": "stop sign", "parkuhr": "parking meter",
            "bank": "bench", "sitzbank": "bench", "frisbee": "frisbee", "ski": "skis", "skier": "skis", "snowboard": "snowboard", "ball": "sports ball", "fussball": "sports ball",
            "drachen": "kite", "baseballschlager": "baseball bat", "baseballhandschuh": "baseball glove", "skateboard": "skateboard", "surfbrett": "surfboard",
            "tennisschlager": "tennis racket", "flasche": "bottle", "wasserflasche": "bottle", "gabel": "fork", "messer": "knife", "loffel": "spoon", "schussel": "bowl",
            "schale": "bowl", "banane": "banana", "apfel": "apple", "sandwich": "sandwich", "brot": "sandwich", "orange": "orange", "brokkoli": "broccoli", "karotte": "carrot",
            "mohre": "carrot", "hotdog": "hot dog", "pizza": "pizza", "donut": "donut", "kuchen": "cake", "torte": "cake", "bett": "bed", "toilette": "toilet", "klo": "toilet",
            "laptop": "laptop", "maus": "mouse", "tastatur": "keyboard", "keyboard": "keyboard", "person": "person", "mensch": "person"}
ARTIKEL = ("der", "die", "das", "den", "dem", "des", "ein", "eine", "einen", "einem", "einer", "mein", "meine", "meinen", "meinem", "dein", "deine", "deinen",
           "diese", "diesen", "dieses", "dieser", "jene", "jenen", "auf", "zu", "zum", "zur")
FUELL = ("an", "bitte", "mal", "kurz", "dort", "da", "hier", "jetzt", "drueben", "druben", "vorne", "hinten")


def _n(t):
    t = unicodedata.normalize("NFKD", str(t).lower()).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", t.replace("ae", "a").replace("oe", "o").replace("ue", "u")).strip(" .!?,")


_INDEX = {}
for _k in COCO:
    _INDEX[_n(_k)] = _k
    _INDEX[_n(DEUTSCH[_k])] = _k
for _k, _v in SYNONYME.items():
    _INDEX.setdefault(_n(_k), _v)


def klasse(name):
    """Wort (deutsch oder englisch, mit Artikel, Plural) -> COCO-Klasse oder None"""
    w = [x for x in _n(name).split(" ") if x]
    while w and w[0] in ARTIKEL:
        w = w[1:]
    while w and w[-1] in FUELL:
        w = w[:-1]
    if not w:
        return None
    s = " ".join(w)
    if s in _INDEX:
        return _INDEX[s]
    for end in ("nen", "en", "er", "n", "e", "s"):
        if s.endswith(end) and len(s) - len(end) >= 3 and s[:-len(end)] in _INDEX:
            return _INDEX[s[:-len(end)]]
    if len(w) > 1 and w[-1] in _INDEX:                      # "kleine Tasse", "rote Flasche"
        return _INDEX[w[-1]]
    return None


def deutsch(coco):
    return DEUTSCH.get(coco, coco)


def flaeche(box):
    return max(0.0, float(box[2])) * max(0.0, float(box[3]))


def iou(a, b):
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[0] + a[2], b[0] + b[2]), min(a[1] + a[3], b[1] + b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    u = flaeche(a) + flaeche(b) - inter
    return inter / u if u > 0 else 0.0


def ziel_fuer(name, erkennungen, vorher=None):
    """groesstes Objekt der gesuchten Klasse aus [(klasse_de, klasse_en, (x, y, w, h), score)]; vorher = Kasten des bisherigen Ziels (Klebrigkeit). -> Eintrag oder None"""
    k = klasse(name) if name not in COCO else name
    if k is None:
        return None
    best, bs = None, -1.0
    for e in erkennungen:
        if e[1] != k:
            continue
        s = flaeche(e[2]) * (KLEBRIG if (vorher is not None and iou(e[2], vorher) > 0.3) else 1.0)
        if s > bs:
            best, bs = e, s
    return best


def _nms(boxen, scores, schwelle_iou):
    """boxen [(x, y, w, h)], scores -> behaltene Indizes (gierig, absteigend nach Score)"""
    reihe = sorted(range(len(boxen)), key=lambda i: -scores[i])
    behalten = []
    for i in reihe:
        if all(iou(boxen[i], boxen[j]) < schwelle_iou for j in behalten):
            behalten.append(i)
    return behalten


def nachbereiten(out, sk, w, h, schwelle=SCHWELLE, iou_nms=IOU_NMS, max_n=30):
    """Rohausgabe (84 x N: cx, cy, bw, bh, 80 Klassenwerte; Kasten in Eingabe-Pixeln) -> [(klasse_de, klasse_en, (x, y, w, h) in Bildpixeln, score)], nach Flaeche absteigend.
    sk = Eingabe-Pixel je Bildpixel (Letterbox-Massstab, Bild oben links eingesetzt)."""
    import numpy as np
    out = np.asarray(out, dtype=np.float32)
    if out.ndim == 3:
        out = out[0]
    if out.shape[0] != 84 and out.shape[1] == 84:
        out = out.T
    sc = out[4:].T
    kl = sc.argmax(1)
    cf = sc[np.arange(len(kl)), kl]
    m = cf >= schwelle
    if not m.any():
        return []
    bx, cf, kl = out[:4].T[m], cf[m], kl[m]
    roh = []
    for (cx, cy, bw, bh), c, k in zip(bx, cf, kl):
        x = (float(cx) - float(bw) / 2.0) / sk
        y = (float(cy) - float(bh) / 2.0) / sk
        ww, hh = float(bw) / sk, float(bh) / sk
        x0, y0 = max(0.0, min(w, x)), max(0.0, min(h, y))
        x1, y1 = max(0.0, min(w, x + ww)), max(0.0, min(h, y + hh))
        if x1 - x0 < 3 or y1 - y0 < 3:
            continue
        roh.append((int(k), (x0, y0, x1 - x0, y1 - y0), float(c)))
    ergebnis = []
    for k in set(r[0] for r in roh):
        idx = [i for i, r in enumerate(roh) if r[0] == k]
        keep = _nms([roh[i][1] for i in idx], [roh[i][2] for i in idx], iou_nms)
        for j in keep:
            _, b, c = roh[idx[j]]
            name = COCO[k]
            ergebnis.append((deutsch(name), name, tuple(round(v, 1) for v in b), round(c, 3)))
    ergebnis.sort(key=lambda e: -flaeche(e[2]))
    return ergebnis[:max_n]


def richtung(tr, pose, kal, f_face=None, w_face=None):
    """Treffer (cx, cy, w, h in Bildpixeln) + Kopflage zur Bildzeit (pan, tilt) + Kalibrierung (pan_vz, tilt_vz, pan_skala, tilt_skala) -> (pan_soll, tilt_soll).
    Dieselbe Rechnung wie fuer Gesichter (kopfd.blick_faces); die Brennweite des Gesichtshelfers (f_face fuer Breite w_face) wird auf das kleinere Bild umgerechnet,
    ohne Gesichtsnachricht gilt der gemessene Wert 0.775 * Breite (992 px bei 1280)."""
    import regler as RG
    w = float(tr["w"])
    f_px = float(f_face) * w / float(w_face) if (f_face and w_face) else 0.775 * w
    ex, ey = RG.winkelfehler(tr["cx"], tr["cy"], w, tr["h"], f_px)
    pan = pose[0] + ex * getattr(kal, "pan_vz", 1.0) / max(getattr(kal, "pan_skala", 1.0) or 1.0, 0.2)
    tilt = pose[1] + ey * getattr(kal, "tilt_vz", 1.0) / max(getattr(kal, "tilt_skala", 1.0) or 1.0, 0.2)
    return round(pan, 1), round(tilt, 1)


class Detektor:
    """yolov8n.onnx ueber onnxruntime (CPU, 1 Thread: der Kopfdienst hat 50 % CPU-Quote). Laedt erst beim ersten Einsatz (laden()). Misst seine Laufzeit."""
    def __init__(self, pfad=None, threads=1):
        self.pfad = pfad or (MODELL if os.path.exists(MODELL) else MODELL_ALT)
        self.threads = threads
        self.s = None
        self.name = None
        self.eingabe = EINGABE
        self.n = 0
        self.ms_letzte = None
        self.ms_summe = 0.0
        self.lade_s = None

    def laden(self):
        if self.s is not None:
            return True
        import onnxruntime as ort
        t0 = time.time()
        so = ort.SessionOptions()
        so.intra_op_num_threads = self.threads
        so.inter_op_num_threads = 1
        self.s = ort.InferenceSession(self.pfad, so, providers=["CPUExecutionProvider"])
        i = self.s.get_inputs()[0]
        self.name = i.name
        if isinstance(i.shape[-1], int) and i.shape[-1] > 0:
            self.eingabe = int(i.shape[-1])
        self.lade_s = round(time.time() - t0, 2)
        return True

    def erkenne(self, frame, schwelle=SCHWELLE):
        """BGR-Bild (h, w, 3) -> [(klasse_de, klasse_en, (x, y, w, h), score)] in Bildpixeln. Das Bild wird nicht behalten."""
        import cv2
        import numpy as np
        self.laden()
        h, w = frame.shape[:2]
        e = self.eingabe
        sk = float(e) / max(h, w)
        nh, nw = max(1, int(round(h * sk))), max(1, int(round(w * sk)))
        img = np.full((e, e, 3), 114, np.uint8)
        img[:nh, :nw] = cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_AREA if sk < 1.0 else cv2.INTER_LINEAR)
        x = img[:, :, ::-1].transpose(2, 0, 1)[None].astype(np.float32) / 255.0
        t0 = time.time()
        out = self.s.run(None, {self.name: np.ascontiguousarray(x)})[0]
        ms = (time.time() - t0) * 1000.0
        self.n += 1
        self.ms_letzte = round(ms, 1)
        self.ms_summe += ms
        return nachbereiten(out, sk, w, h, schwelle)

    def stand(self):
        return {"geladen": self.s is not None, "modell": os.path.basename(self.pfad), "eingabe": self.eingabe, "threads": self.threads, "laeufe": self.n,
                "ms_letzte": self.ms_letzte, "ms_mittel": round(self.ms_summe / self.n, 1) if self.n else None, "lade_s": self.lade_s}


class Objektblick:
    """Zustand des Objektwunsches: was gesucht wird, bis wann, was zuletzt gesehen wurde, der Treffer. Reine Logik; Zeit von aussen (testbar).
    Der Wunsch steht als kleine JSON-Datei (0600) im Laufzeitverzeichnis des Kopfes: daran erkennt der Sichtdienst, dass er Bilder zuspielen soll."""
    def __init__(self, wunsch_datei=None, uhr=time.time):
        self.uhr = uhr
        self.wunsch_datei = wunsch_datei
        self.wunsch = None                 # dict(name, klasse, bis, t, halten)
        self.treffer = None                # dict(ts, klasse, box, score, pan, tilt)
        self.letzte_ts = 0.0               # Zeit des letzten verarbeiteten Bildes
        self.letzte_erkennung = 0.0        # Zeit des letzten Erkennerlaufs (Budget: hoechstens 3/s)
        self.bilder = 0                    # verarbeitete Bilder gesamt
        self.bilder_wunsch = 0             # verarbeitete Bilder im laufenden Wunsch
        self.gesehen = collections.deque(maxlen=400)   # (t, klasse_en)
        self.ereignis = threading.Event()
        self.grund = None                  # letzter Abschlussgrund
        self.wuensche = 0
        self.treffer_n = 0
        self.anvisiert = None              # (pan, tilt) zuletzt an den Regler gegeben
        self.anvisiert_n = 0

    # ------------------------------------------------------------ Wunsch
    def starte(self, name, klasse_en, sekunden=HALTEN_S, jetzt=None, halten=False):
        jetzt = jetzt or self.uhr()
        self.wunsch = {"name": name, "klasse": klasse_en, "bis": jetzt + float(sekunden), "t": jetzt, "halten": bool(halten)}
        self.treffer, self.grund, self.bilder_wunsch, self.anvisiert = None, None, 0, None
        self.wuensche += 1
        self.ereignis.clear()
        self._schreibe_wunsch()
        return self.wunsch

    def aktiv(self, jetzt=None):
        jetzt = jetzt or self.uhr()
        if self.wunsch is None:
            return False
        if jetzt >= self.wunsch["bis"]:
            self.beende("abgelaufen", jetzt)
            return False
        return True

    def rest_s(self, jetzt=None):
        jetzt = jetzt or self.uhr()
        return max(0.0, self.wunsch["bis"] - jetzt) if self.wunsch else 0.0

    def braucht_erkennung(self, jetzt=None):
        """nur solange ein Wunsch aktiv ist und hoechstens alle MIN_ABSTAND_S: Budget fuer die Gesichtsverfolgung bleibt"""
        jetzt = jetzt or self.uhr()
        return self.aktiv(jetzt) and (jetzt - self.letzte_erkennung) >= MIN_ABSTAND_S

    def beende(self, grund="beendet", jetzt=None):
        self.wunsch = None
        self.grund = grund
        self._loesche_wunsch()
        self.ereignis.set()

    # ------------------------------------------------------------ Ergebnis eines Bildes
    def verarbeite(self, erkennungen, ts, w, h, jetzt=None):
        """Erkennungen eines Bildes -> Treffer-Dict (klasse, box, score, cx, cy, w, h, ts) oder None. Zaehlt Gesehenes, weckt Wartende."""
        jetzt = jetzt or self.uhr()
        self.letzte_erkennung = jetzt
        self.letzte_ts = ts
        self.bilder += 1
        for e in erkennungen:
            self.gesehen.append((jetzt, e[1]))
        tr = None
        if self.wunsch is not None and jetzt < self.wunsch["bis"]:
            self.bilder_wunsch += 1
            z = ziel_fuer(self.wunsch["klasse"], erkennungen, self.treffer["box"] if self.treffer else None)
            if z is not None:
                b = z[2]
                tr = {"ts": ts, "klasse": z[1], "name": z[0], "box": b, "score": z[3], "cx": b[0] + b[2] / 2.0, "cy": b[1] + b[3] / 2.0, "w": w, "h": h}
                self.treffer = tr
                self.treffer_n += 1
        self.ereignis.set()
        return tr

    def gesehen_namen(self, n=3, jetzt=None, fenster=GESEHEN_S):
        """die bis zu n haeufigsten Klassen der letzten Sekunden (deutsch), nur Namen"""
        jetzt = jetzt or self.uhr()
        z = collections.Counter(k for t, k in self.gesehen if jetzt - t <= fenster)
        return [deutsch(k) for k, _ in z.most_common(n)]

    def gesehen_zaehler(self, jetzt=None, fenster=GESEHEN_S):
        jetzt = jetzt or self.uhr()
        return dict(collections.Counter(deutsch(k) for t, k in self.gesehen if jetzt - t <= fenster))

    def stand(self, detektor=None, jetzt=None):
        jetzt = jetzt or self.uhr()
        akt = self.aktiv(jetzt)
        d = {"aktiv": akt, "ziel": deutsch(self.wunsch["klasse"]) if akt else None, "klasse": self.wunsch["klasse"] if akt else None, "rest_s": round(self.rest_s(jetzt)) if akt else 0,
             "bilder": self.bilder, "bilder_wunsch": self.bilder_wunsch, "treffer": None if not self.treffer else {k: self.treffer[k] for k in ("klasse", "name", "score", "box")},
             "treffer_alter_s": None if not self.treffer else round(jetzt - self.treffer["ts"], 1), "gesehen": self.gesehen_namen(3, jetzt), "gesehen_zaehler": self.gesehen_zaehler(jetzt),
             "letztes_bild_s": None if not self.letzte_ts else round(jetzt - self.letzte_ts, 1), "grund": self.grund, "wuensche": self.wuensche, "treffer_n": self.treffer_n,
             "anvisiert": self.anvisiert, "anvisiert_n": self.anvisiert_n}
        if detektor is not None:
            ds = detektor.stand()
            d.update({"ms_letzte": ds["ms_letzte"], "ms_mittel": ds["ms_mittel"], "modell": ds["modell"], "eingabe": ds["eingabe"], "geladen": ds["geladen"]})
        return d

    # ------------------------------------------------------------ Wunsch-Datei (fuer den Sichtdienst)
    def _schreibe_wunsch(self):
        if not self.wunsch_datei or self.wunsch is None:
            return
        try:
            tmp = self.wunsch_datei + ".tmp"
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as fh:
                json.dump({"bis": self.wunsch["bis"], "klasse": self.wunsch["klasse"], "breite": EINGABE, "seit": self.wunsch["t"]}, fh)
            os.replace(tmp, self.wunsch_datei)
        except OSError:
            pass

    def _loesche_wunsch(self):
        if not self.wunsch_datei:
            return
        try:
            os.remove(self.wunsch_datei)
        except OSError:
            pass
