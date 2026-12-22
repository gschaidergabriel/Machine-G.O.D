"""Owner commands of the Telegram bridge (host side): property status, stills, gates, switches.

Deterministic on purpose: no language model decides anything here. Only the paired owner chat reaches this code.
Camera, screen and gate work lives in small helper programs in ~/bin that this module only CALLS (argv list, no shell),
so the camera stack keeps its own privacy locks:
  kamerad-lage --kurz | kamerad-alarme status|an|aus
  mgd-sicht-bild [--gesicht] WORDS | mgd-sicht-schirm   print ONE jpeg path, rc 0; rc 3 = locked/private
  mgd-tor oeffnen|schliessen|status [links|rechts|beide|NAME]   rc 0 + text; rc 2 = not configured
Images only go out while <dir>/bilder.on exists ("Bilder an" / "Bilder aus"). Gate commands are logged to <dir>/tor.log.
"""
import os
import re
import subprocess
import time
from pathlib import Path

BIN = Path(os.getenv("MGD_SICHT_BIN", "~/bin")).expanduser()
TEXT_MAX = 3500
_UMLAUT = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})
_SIDES = (("links", "link"), ("rechts", "recht"), ("vorne", "vorn"), ("hinten", "hint"),
          ("erste", "erst"), ("zweite", "zweit"), ("eins", "eins"), ("zwei", "zwei"))


# "wo ist Philipp?", "wo sind die Ziegen", "wer ist im Garten", "was ist auf dem Grundstueck", "wer oder was ist da".
# Short questions only (<= 7 words), so chat like "wo ist der Unterschied zwischen A und B" still goes to Machine God.
_ORT = r"(im|in|am|auf|bei|da|hier|draussen|drinnen|daheim|zuhause|vorm|hinterm)"
_WO = (r"\bwo (ist|sind|steckt|stecken|war|waren|befindet|befinden)\b|\bwer (und|oder) was\b|"
       rf"\bwer (ist|sind|war|laeuft|steht) (\w+ )?{_ORT}\b|\b(was|welche\w*) (ist|sind|laeuft|bewegt|steht) (\w+ )?(im|in|am|auf|bei|draussen|drinnen)\b")
WO_MAX_WORTE = 7
_GANZ = r"grundstueck|gelaende|draussen|\bda\b|\bhier\b|wer (und|oder) was|^\s*$"


def norm(text):
    return text.lower().translate(_UMLAUT)


def route(text):
    """-> (kind, arg) or None. kinds: schalter, tor, schirm, bild, lage."""
    t = norm(text.strip())
    m = re.match(r"^/?(bilder|alarme)\s+(an|aus|status)\b", t)
    if m:
        return "schalter", (m.group(1), m.group(2))
    if re.search(r"\b(tor|tore|toren|zufahrt)\b", t) or t.startswith("/tor"):
        verb = re.search(r"\b(oeffne\w*|auf ?mach\w*|aufmachen|schliess\w*|zu ?mach\w*|zumachen)\b", t)
        if verb or t.startswith("/tor"):
            word = verb.group(1) if verb else ""
            action = "schliessen" if re.match(r"schliess|zu", word) else ("oeffnen" if word else "status")
            which = "beide" if re.search(r"\bbeide\w*\b", t) else next(
                (w for w, stem in _SIDES if re.search(rf"\b{stem}\w*\b", t)), None)
            return "tor", (action, which)
    if re.search(r"bildschirm|screenshot|schirmfoto|\bdesktop\b", t):
        return "schirm", None
    if t.startswith("/bild") or (re.search(r"\b(foto|bild|snapshot|standbild|kamerabild|livebild)\b", t)
                                 and re.search(r"kamera|\btor\b|zufahrt|haus|\bhof\b|garten|person|gesicht|draussen|vor dem", t)):
        return "bild", (re.sub(r"^/bild\s*", "", t), "gesicht" in t)
    if re.match(r"^/wo\b", t) or (len(t.split()) <= WO_MAX_WORTE and re.search(_WO, t)):
        return "wo", re.sub(r"^/wo\b\s*", "", text.strip(), flags=re.I).lstrip("-").strip()
    if t.startswith("/lage") or (re.search(r"grundstueck|gelaende|zufahrt|draussen|aussen|\bhof\b", t)
                                 and re.search(r"\bok\b|ordnung|\bgut\b|lage|sicher|passt|nachschau|schau", t)):
        return "lage", None
    return None


def run(name, *args, timeout=60):
    """-> (rc, stdout) of ~/bin/<name>; rc -1 = missing, -2 = timeout. Never a shell."""
    exe = BIN / name
    if not exe.is_file():
        return -1, ""
    try:
        done = subprocess.run([str(exe), *args], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return -2, ""
    return done.returncode, done.stdout.strip()


class Sicht:
    def __init__(self, directory, send, photo, runner=run, clock=time.time):
        self.dir, self.send, self.photo, self.run, self.clock = Path(directory), send, photo, runner, clock

    @property
    def bilder_an(self):
        return (self.dir / "bilder.on").exists()

    def handle(self, chat_id, kind, arg):
        getattr(self, "_" + kind)(chat_id, arg)

    def _missing(self, chat_id, name):
        self.send(chat_id, f"Das ist auf diesem Rechner noch nicht eingerichtet ({name} fehlt). Ich sage es lieber ehrlich, als so zu tun.")

    def _schalter(self, chat_id, arg):
        what, how = arg
        if what == "bilder":
            flag = self.dir / "bilder.on"
            if how == "an":
                flag.touch(mode=0o600)
            elif how == "aus":
                flag.unlink(missing_ok=True)
            self.send(chat_id, "Bilder sind jetzt " + ("AN: ich darf dir Fotos schicken." if self.bilder_an else "AUS: ich schicke dir keine Bilder."))
            return
        rc, out = self.run("kamerad-alarme", how)
        if rc == -1:
            return self._missing(chat_id, "kamerad-alarme")
        self.send(chat_id, ("Alarme: " + how + ".\n" if how != "status" else "") + (out[:TEXT_MAX] or f"(keine Ausgabe, rc {rc})"))

    def _lage(self, chat_id, _):
        rc, out = self.run("kamerad-lage", "--kurz", timeout=90)
        if rc == -1:
            return self._missing(chat_id, "kamerad-lage")
        if rc != 0 or not out:
            return self.send(chat_id, f"Ich konnte das Lagebild gerade nicht holen (rc {rc}). Bitte gleich nochmal fragen.")
        self.send(chat_id, ("Lagebild vom Grundstueck:\n" + out)[:TEXT_MAX])

    def _wo(self, chat_id, frage):
        q = norm(frage)
        if re.search(_GANZ, q) and not re.search(r"\bwo (ist|sind|steckt|stecken)\b", q):
            name, args = "kamerad-lage", ()
        else:
            name, args = "kamerad-frage", (frage,)
        rc, out = self.run(name, *args, timeout=90)
        if rc == -1:
            return self._missing(chat_id, name)
        if rc != 0 or not out:
            return self.send(chat_id, f"Ich konnte das gerade nicht beantworten (rc {rc}). Bitte gleich nochmal fragen.")
        self.send(chat_id, out[:TEXT_MAX])

    def _bild(self, chat_id, arg):
        place, face = arg
        self._foto(chat_id, "mgd-sicht-bild", (["--gesicht"] if face else []) + place.split(), place or "Kamera")

    def _schirm(self, chat_id, _):
        self._foto(chat_id, "mgd-sicht-schirm", [], "Bildschirm")

    def _foto(self, chat_id, helper, args, caption):
        if not self.bilder_an:
            return self.send(chat_id, "Bilder sind bei dir aus (deine Regel: keine Bilder). Schreib \"Bilder an\", dann schicke ich sie.")
        rc, out = self.run(helper, *args, timeout=60)
        if rc == -1:
            return self._missing(chat_id, helper)
        if rc == 3:
            return self.send(chat_id, "Dort darf ich gerade kein Bild machen (Sperre oder Privatzone der Kamera).")
        path = Path(out.splitlines()[-1]) if out else None
        if rc != 0 or path is None or not path.is_file():
            return self.send(chat_id, f"Bild konnte nicht erstellt werden (rc {rc}).")
        try:
            self.photo(chat_id, str(path), caption + " " + time.strftime("%H:%M", time.localtime(self.clock())))
        finally:
            path.unlink(missing_ok=True)

    def _tor(self, chat_id, arg):
        action, which = arg
        if action != "status" and which is None:
            return self.send(chat_id, "Welches Tor? Schreib: \"oeffne beide Tore\" oder nenne das Tor (zum Beispiel links oder rechts).")
        rc, out = self.run("mgd-tor", action, *([which] if which else []), timeout=60)
        with open(self.dir / "tor.log", "a", encoding="utf-8") as log:
            log.write(f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(self.clock()))} {action} {which} rc={rc}\n")
        if rc in (-1, 2):
            return self.send(chat_id, "Die Torsteuerung ist noch nicht eingerichtet. Sag mir, wie die Tore angesteuert werden "
                                      "(Funk, Relais an der Kamera, Shelly, App), dann baue ich sie ein. Ich habe nichts bewegt.")
        self.send(chat_id, (out[:TEXT_MAX] or "Befehl ausgefuehrt.") if rc == 0 else f"Das Tor hat nicht reagiert (rc {rc}). Ich habe es nicht erneut versucht.")
