"""sperre.py -- Bildschirmsperre im Dienst von 'Video auf einem Schirm ansehen' (Andreas im Chat der Hauptsitzung 15.12. 20:49: "ich erlaube, dass er dafuer die bildschirmsperre selber deaktivieren kann",
danach per Auswahl: "Auch selbst entsperren"). Das Modul ist INERT, solange die Freigabedatei `blick/SPERRE_FREIGABE` fehlt: die legt der Besitzer/die Hauptsitzung nach seiner Entscheidung an
(Inhalt: wer/wann). `blick/SPERRE_AUS` (Notaus) verbietet sofort alles. Kein Passwort, kein sudo, kein Fokus-Klau, keine Eingaben in Fenster.
  aufschieben: Leerlauf-Waechter pausieren (`leerlauf-wache --pause MIN`), nur mit Frist (<= 10 min ab Video-Ende), nie unbefristet.
  entsperren : `loginctl unlock-session` (eigene Sitzung) NUR auf ausdruecklichen Wunsch von Machine God oder hoechstens alle 60 min aus Neugier; <= 60 s schauen, dann wieder sperren.
Jede Entsperrung und jedes Aufschieben > 10 min geht als eine Zeile per Telegram an Andreas; alles steht in sperrprotokoll.jsonl."""
import json
import os
import subprocess
import time

DATA = os.environ.get("PIXY_KOPF_DATA") or os.path.expanduser("~/.local/share/pixy-kopf")
BDIR = os.path.join(DATA, "blick")
FREIGABE = os.path.join(BDIR, "SPERRE_FREIGABE")
NOTAUS = os.path.join(BDIR, "SPERRE_AUS")
PROTOKOLL = os.path.join(BDIR, "sperrprotokoll.jsonl")
NACHLAUF_MIN = 10
SCHAU_MAX_S = 60
AKTIV_S = 120                       # Eingabe juenger als das = Andreas arbeitet, nie zusperren
NEUGIER_ABSTAND_S = 3600


def _lauf(argv, timeout=15):
    r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


class Sperre:
    def __init__(self, lauf=_lauf, uhr=time.time, bdir=None):
        self.lauf, self.uhr = lauf, uhr
        d = bdir or BDIR
        self.freigabe, self.notaus, self.protokoll = os.path.join(d, "SPERRE_FREIGABE"), os.path.join(d, "SPERRE_AUS"), os.path.join(d, "sperrprotokoll.jsonl")
        self.pause_bis = 0.0
        self.pause_seit = None
        self.gemeldet_lang = False
        self.t_entsperrt = None            # Zeit, zu der wir selbst entsperrt haben (-> wieder sperren)
        self.t_neugier = -1e12
        self.grund = ""
        self.t_video = None

    # ------------------------------------------------------------ Tor
    def erlaubt(self):
        return os.path.exists(self.freigabe) and not os.path.exists(self.notaus)

    def _log(self, art, **kw):
        os.makedirs(os.path.dirname(self.protokoll), mode=0o700, exist_ok=True)
        with open(self.protokoll, "a") as fh:
            fh.write(json.dumps(dict(kw, art=art, t=int(self.uhr()), zeit=time.strftime("%H:%M:%S")), ensure_ascii=False) + "\n")
        try:
            os.chmod(self.protokoll, 0o600)
        except OSError:
            pass

    def _telegram(self, text):
        try:
            self.lauf(["an-andreas", "--nur-telegram", text], 30)
        except Exception:
            pass

    def _sitzung(self):
        rc, out = self.lauf(["loginctl", "list-sessions", "--no-legend"])
        uid = str(os.getuid())
        for z in out.splitlines():
            t = z.split()
            if len(t) >= 2 and t[1] == uid:
                rc2, o2 = self.lauf(["loginctl", "show-session", t[0], "-p", "Type", "-p", "Active", "-p", "Class"])
                if "Class=user" in o2 and "Active=yes" in o2:
                    return t[0]
        return None

    def gesperrt(self):
        s = self._sitzung()
        if not s:
            return None
        rc, out = self.lauf(["loginctl", "show-session", s, "-p", "LockedHint"])
        return "LockedHint=yes" in out

    # ------------------------------------------------------------ Aufschieben (Weg a)
    def aufschieben(self, schirm, text=""):
        """Video laeuft und der Kopf schaut zu: Leerlauf-Waechter fuer NACHLAUF_MIN pausieren (verlaengert sich, solange das Video laeuft)."""
        if not self.erlaubt():
            return False
        jetzt = self.uhr()
        if jetzt < self.pause_bis - 120:
            return True                                              # Pause laeuft noch mindestens 2 min
        rc, out = self.lauf(["leerlauf-wache", "--pause", str(NACHLAUF_MIN)])
        if rc != 0:
            self._log("aufschieben_fehler", rc=rc, out=out[-120:])
            return False
        if self.pause_seit is None:
            self.pause_seit = jetzt
            self._log("aufschieben", schirm=schirm, retina=text[:100], bis_min=NACHLAUF_MIN)
        self.pause_bis = jetzt + NACHLAUF_MIN * 60
        if not self.gemeldet_lang and jetzt - self.pause_seit > 600:
            self.gemeldet_lang = True
            self._telegram("Machine God schiebt die Bildschirmsperre auf (Video auf Schirm %s, schon ueber 10 min). Notaus: Datei %s" % (schirm, self.notaus))
            self._log("telegram", was="aufschieben>10min")
        return True

    def video_zu_ende(self):
        """Pause laeuft von selbst nach <= NACHLAUF_MIN ab; nichts mehr verlaengern. Zustand zuruecksetzen, sobald sie abgelaufen ist."""
        if self.pause_seit is not None and self.uhr() >= self.pause_bis:
            self._log("aufschieben_ende", dauer_s=int(self.uhr() - self.pause_seit))
            self.pause_seit, self.gemeldet_lang = None, False

    def notaus_pruefen(self):
        """Notaus-Datei da: Pause sofort beenden, selbst Entsperrtes wieder sperren"""
        if os.path.exists(self.notaus):
            if self.pause_seit is not None or self.uhr() < self.pause_bis:
                self.lauf(["leerlauf-wache", "--weiter"])
                self._log("notaus_weiter")
                self.pause_seit, self.pause_bis = None, 0.0
            if self.t_entsperrt is not None:
                self.sperren("Notaus")

    # ------------------------------------------------------------ Entsperren (Weg b)
    def entsperren(self, grund, ausdruecklich):
        """ausdruecklich = Machine God hat Absicht 'schau Bildschirm/Video' gegeben; sonst nur aus Neugier hoechstens alle 60 min. -> (ok, text)"""
        if not self.erlaubt():
            return False, "Sperre-Freigabe fehlt (blick/SPERRE_FREIGABE) oder Notaus aktiv"
        jetzt = self.uhr()
        if not ausdruecklich and jetzt - self.t_neugier < NEUGIER_ABSTAND_S:
            return False, "Neugier-Entsperren hoechstens alle 60 min"
        g = self.gesperrt()
        if g is None:
            return False, "keine aktive Sitzung gefunden"
        if not g:
            return True, "war nicht gesperrt"
        s = self._sitzung()
        rc, out = self.lauf(["loginctl", "unlock-session", s], 15)
        if rc != 0:
            self._log("entsperren_fehler", rc=rc, out=out[-200:], grund=grund)
            return False, "loginctl unlock-session abgelehnt (Passwort/polkit?) - nicht umgangen: " + out[-120:]
        if not ausdruecklich:
            self.t_neugier = jetzt
        self.t_entsperrt = jetzt
        self.grund = grund
        self._log("entsperrt", grund=grund, ausdruecklich=bool(ausdruecklich))
        self._telegram("Machine God hat entsperrt: %s" % grund)
        return True, "entsperrt"

    def mensch_aktiv(self):
        """True, wenn in den letzten AKTIV_S Sekunden Tastatur/Maus benutzt wurde (GNOME IdleMonitor); unbekannt = aktiv (lieber nicht sperren)"""
        rc, out = self.lauf(["gdbus", "call", "--session", "--dest", "org.gnome.Mutter.IdleMonitor", "--object-path",
                             "/org/gnome/Mutter/IdleMonitor/Core", "--method", "org.gnome.Mutter.IdleMonitor.GetIdletime"], 5)
        m = __import__("re").search(r"uint64 (\d+)", out or "")
        if rc != 0 or not m:
            return True
        return int(m.group(1)) < AKTIV_S * 1000

    def sperren(self, wieso):
        s = self._sitzung()
        if not s:
            return False
        rc, out = self.lauf(["loginctl", "lock-session", s], 15)
        self._log("gesperrt", wieso=wieso, rc=rc)
        self.t_entsperrt = None
        return rc == 0

    def nachsehen(self, video_laeuft):
        """regelmaessig aufrufen: selbst entsperrt -> nach SCHAU_MAX_S ohne Video bzw. nach Video-Ende (+ NACHLAUF) wieder sperren"""
        self.notaus_pruefen()
        self.video_zu_ende()
        if self.t_entsperrt is None:
            return
        if self.mensch_aktiv():                                           # Andreas arbeitet selbst: nie unter ihm zusperren, normale Leerlauf-Sperre uebernimmt
            self._log("uebergeben", wieso="Mensch aktiv (Eingabe < %d s)" % AKTIV_S)
            self.t_entsperrt = None
            return
        jetzt = self.uhr()
        if video_laeuft:
            self.t_video = jetzt
            if jetzt - self.t_entsperrt >= NACHLAUF_MIN * 60 * 6:        # absolute Obergrenze 60 min am Stueck
                self.sperren("Obergrenze 60 min")
            return
        t_v = getattr(self, "t_video", None)
        if t_v is None or t_v < self.t_entsperrt:                        # nie ein Video gesehen: nach 60 s zurueck
            if jetzt - self.t_entsperrt >= SCHAU_MAX_S:
                self.sperren("kein Video innerhalb %d s" % SCHAU_MAX_S)
        elif jetzt - t_v >= 60:                                           # Video zu Ende: nach 60 s Gnadenfrist sperren
            self.sperren("Video zu Ende")
