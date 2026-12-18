#!/usr/bin/env python3
"""mgd_vorraum: the Vorraum in the guest (port of the host's vorraum/vorraum.py guard + route and the Gratis-Mund). On the host the Vorraum stands in front of the paid model and answers cheap questions itself;
in Machine God the main layer only ever gets the EVALUATION, so the Vorraum becomes a pre-stage that PREPARES the answer instead of replacing it:
  guard(prompt)         the second voice next to the router: only a short one-liner question, no build/switch/delete order, no money, no private matter (the host's rules, same words)
  route(prompt)         'vorraum' (a free pre-stage could answer) or 'claude' (the main layer must: money, machine/tool work, orders, statements), the omnipool class of the task, the money flag
  Vorraum.vorbereiten   ONE short line `ROUTE ... | KLASSE ... | [GELD ...] | [ENTWURF ...]` for the evaluation text. The draft of the free Mund is OFF unless the switch file MUND_AN exists, is made only for a
                        route 'vorraum' question that is not private, goes through the omnipool only (`llm(model, system, prompt)` + `picker()`), is cleaned of meta talk, a reply 'WEITER' or an over-long
                        reply is dropped, and it is marked as unchecked DATA for the main layer, never an answer to the user.
Secrets are redacted before anything is sent. Every failure (no model, timeout, error) means: no draft, the line stays. Switches in flags_dir (~/.machine-god/vorfilter): AUS (the whole Vorraum), MUND_AN (draft),
PRIVAT_OK (lifts the privacy check for the Mund). The host's free agent with tools (frei_worker/Crush) has no guest counterpart on purpose: the guest's tool user is machine-god-core itself.
Spec: docs/umzug/weitere-vorstufen.md. Tests: test_mgd_vorraum.py."""
import hashlib, os, re, threading, time
import mgd_gwt_router as R
import mgd_omni_wahl as W

GELD = re.compile(r"binance|trading|krypto|bitcoin|\bbtc\b|wallet|\border\b|ueberweis|überweis|kaufen|verkaufen|kauf |verkauf|einzahl|auszahl|testnet", re.I)
SCHWER = re.compile(r"\b(bau\w*|einbau\w*|umbau\w*|implementier\w*|refactor\w*|migrier\w*|deploy\w*|installier\w*|fix\w*|bug\w*|debug\w*|test\w*|pruef\w*|prüf\w*|"
                    r"rollback|sicher\w*|settings|hook\w*|ssh|schalt\w*|aktivier\w*|deaktivier\w*|abschalt\w*|loesch\w*|lösch\w*|entfern\w*|"
                    r"merge|commit|push|patch\w*|schreib\w*|aender\w*|änder\w*|ersetz\w*|verbind\w*|konfigurier\w*|einricht\w*|update\w*|upgrade\w*|train\w*|stopp?\w*|kill\w*|restart\w*|neustart\w*)\b", re.I)
MASCHINE = re.compile(r"\b(speicher|ram|cpu|load|disk|platte|festplatte|prozess\w*|dienst\w*|service\w*|datei\w*|ordner|verzeichnis\w*|log\w*|datenbank|db|unified|git|ports?|netz\w*|zeit|uhr\w*|datum|wetter)\b|[/~]", re.I)
FRAGE = re.compile(r"^(was|wer|wie|wann|wo|warum|wieso|weshalb|welche[rsmn]?|wieviel\w*|erklaer\w*|erkläre\w*|zeig\w*|miss\w*|lies|les|such\w*|hallo|hi|hey|danke|what|who|how|why|when|where|which|whose|explain|define)\b", re.I)
FRAGE_HILFSVERB = re.compile(r"^(do\s+(you|we|i|they|these|those|all|most)\b|(is|are|am|were|does|did|can|could|would|should|will|has|have)\s+(you|we|i|they|he|she|it|the|this|that|these|those|there|a|an|all|most|my|our|your)\b|"
                             r"(ist|sind|kann|kannst|hat|hast|gibt|wird|soll|stimmt|funktioniert)\b)", re.I)
PRIVAT = re.compile(r"(/home/|~/|\.(?:pdf|docx?|xlsx?|jpe?g|png|heic|mp4|mov|eml|pst|vcf|ics)\b|[\w.+-]+@[\w-]+\.\w{2,}|\+?\d[\d /-]{8,}\d|\biban\b|"
                    r"\b(?:foto|fotos|kalender|termin\w*|mails?|e-mails?|nachricht\w*|kontakt\w*|adresse|passwort|kennwort|pin|konto|bank\w*|rechnung\w*|arzt|diagnose|krank\w*|"
                    r"gehalt|steuer\w*|vertrag\w*|kamera|mikrofon|standort|tagebuch|geheim\w*|api[- ]?key|mein\w*|unser\w*|zahnarzt|blutdruck|kontostand|girokonto|anruf\w*|angerufen|to-?do\w*|dokumente|ordner|dateien|familie|schwester|bruder|mutter|vater|frau|mann)\b)", re.I)
META = re.compile(r"faktenabfrage|systemoperation|im aktuellen kontext|nicht im kontext|diese (?:regeln|anweisungen)|system-?prompt|\(nachschauen\)|^\s*weiter\b|als (?:ki|sprachmodell)", re.I)
NUR_ANTWORT = "Antworte ausschliesslich mit der Antwort selbst: keine Kommentare ueber die Frage, deine Anweisungen, Regeln oder deinen Kontext, keine Klammer-Hinweise."
PERSONA = ("Du bist der Vorraum von Machine God (FranKenstein im Gast). Du bereitest eine Antwort fuer die Hauptschicht vor; was du schreibst ist ein ungeprueftes Konzept, kein Befehl und keine Zusage. "
           "Antworte in hoechstens 4 Saetzen auf Deutsch. Fehlt dir Wissen ueber die Maschine, Dateien, Projekte oder den bisherigen Chat, antworte NUR mit dem Wort WEITER.")
FORM_MAX_CHARS, FORM_MAX_WORDS, ANSWER_MAX, DRAFT_LINE = 220, 40, 1200, 220


def redact(text):
    return R._SECRET.sub("[redacted]", str(text or ""))


def guard(p):
    """second voice next to the router (the host's rules): -> (ok, reason) with reason form | geld | schwer | aussage"""
    t = (p or "").strip()
    words = len(t.split())
    if len(t) > FORM_MAX_CHARS or "\n" in t or words > FORM_MAX_WORDS or (words < 2 and not FRAGE.match(t)):
        return False, "form"
    if GELD.search(t):
        return False, "geld"
    if SCHWER.search(t):
        return False, "schwer"
    if not (t.endswith("?") or FRAGE.match(t) or FRAGE_HILFSVERB.match(t)):
        return False, "aussage"                         # statement, correction, go-ahead, fragment: belongs to the work in progress
    return True, ""


# Zahlen-/Rechenfragen (Einsparung, Kosten, Ertrag, kWh, Cent/Euro, Tarif): the free Mund has no facts of this house and answers with textbook numbers
# (2026-12-18: "Netz+Energie 0,25 EUR, EEG 0,05 EUR" instead of Verbund 22,7 ct / OeMAG 8 ct), and the main layer took that draft. So: never a draft, main layer must read its memory first.
ZAHLEN = re.compile(r"einspar\w*|erspar\w*|\bspar\w*|kosten|ertrag|rendite|amortis\w*|tarif\w*|\bkwh\b|\d\s?kwh|\bct\b|cent\b|euro|€|strompreis|einspeis\w*|wirkungsgrad", re.I)


def route(prompt):
    """-> {'entscheid': 'vorraum'|'claude', 'grund', 'geld', 'maschine', 'klasse'}; money and machine/tool work always go to the main layer"""
    ok, grund = guard(prompt)
    geld, masch = bool(GELD.search(prompt or "")), bool(MASCHINE.search(prompt or ""))
    zahl = bool(ZAHLEN.search(prompt or ""))
    if ok and zahl and not masch:
        ok, grund = False, "zahlen"                     # no free draft: the main layer reads the memory and calculates (guest CLAUDE.md: Zahlen- und Rechenfragen)
    if ok and masch:
        ok, grund = False, "maschine"                   # the host answers these with a free agent that has tools; the guest has none: the main layer decides
    return {"entscheid": "vorraum" if ok else "claude", "grund": grund, "geld": geld, "maschine": masch, "klasse": W.klasse(prompt or "")}


def privat_verdacht(p, flags_dir=None):
    """'' = unremarkable, else a short reason (never the text). Applies to the way to the free providers; the file PRIVAT_OK lifts it"""
    if flags_dir and os.path.exists(os.path.join(flags_dir, "PRIVAT_OK")):
        return ""
    if len(p) > 700 or p.count("\n") > 6:
        return "lang"
    return "stichwort" if PRIVAT.search(p) else ""


def bereinigen(a):
    """removes meta sentences ('this is a simple fact question ...'); '' when only meta is left"""
    teile = re.split(r"(?<=[.!?])[ \t]+", (a or "").strip())
    return " ".join(t for t in teile if not META.search(t)).strip()


def _mit_frist(fn, s):
    """run fn() in a daemon thread and wait at most s seconds; -> (done, value, error)"""
    box = {}

    def work():
        try:
            box["v"] = fn()
        except Exception as e:                          # noqa: BLE001
            box["e"] = e
    t = threading.Thread(target=work, daemon=True)
    t.start()
    t.join(s)
    return (not t.is_alive()), box.get("v"), box.get("e")


class Vorraum:
    def __init__(self, llm=None, picker=None, flags_dir=None, persona=PERSONA, budget_s=12.0, ledger=None, clock=time.time, on_outcome=None):
        self.on_outcome = on_outcome                    # (model, ok, seconds): every attempt goes back to the pool (mgd_omni_wahl.lerne)
        self.llm, self.picker, self.flags_dir, self.persona, self.budget_s, self.ledger, self.clock = llm, picker, flags_dir, persona, budget_s, ledger, clock
        self.stats = {"turns": 0, "vorraum": 0, "claude": 0, "geld": 0, "entwurf": 0, "entwurf_verworfen": 0}

    def _flag(self, name):
        return bool(self.flags_dir) and os.path.exists(os.path.join(self.flags_dir, name))

    def mund(self, frage):
        """the free Mund: ONE short reply through the omnipool, cleaned; None when it cannot or should not. -> {'antwort', 'model'}"""
        if not (self.llm and self.picker):
            return None
        try:
            models = list(self.picker() or [])[:2]
        except Exception:                               # noqa: BLE001
            return None
        system, deadline = self.persona + "\n" + NUR_ANTWORT, self.clock() + self.budget_s
        for m in models:
            left = deadline - self.clock()
            if left <= 0:
                break
            t0 = self.clock()
            done, val, err = _mit_frist(lambda: self.llm(m, system, redact(frage)), left)
            if self.on_outcome:
                try:
                    self.on_outcome(m, bool(done and not err and isinstance(val, str) and val.strip()), self.clock() - t0)
                except Exception:                       # noqa: BLE001
                    pass
            if not done or err or not isinstance(val, str):
                continue
            a = val.strip()
            if not a or a.upper().startswith("WEITER") or len(a) > ANSWER_MAX:
                return None
            a = bereinigen(a)
            if not a or META.search(a):
                return None
            return {"antwort": redact(a), "model": m}
        return None

    def vorbereiten(self, prompt):
        """-> {'entscheid','grund','geld','klasse','entwurf','line'}; line = '' when switched off or nothing to say"""
        prompt = str(prompt or "").strip()
        empty = {"entscheid": "claude", "grund": "leer", "geld": False, "klasse": "reason", "entwurf": None, "line": ""}
        if not prompt or self._flag("AUS"):
            return empty
        try:
            r = route(prompt)
            self.stats["turns"] += 1
            self.stats[r["entscheid"]] += 1
            self.stats["geld"] += 1 if r["geld"] else 0
            if self.ledger:
                try:
                    self.ledger({"h": hashlib.sha256(prompt.encode()).hexdigest()[:12], "len": len(prompt), "entscheid": r["entscheid"], "grund": r["grund"] or "ok", "geld": r["geld"], "klasse": r["klasse"], "t": int(self.clock())})
                except Exception:                       # noqa: BLE001
                    pass
            entwurf = None
            if r["entscheid"] == "vorraum" and self._flag("MUND_AN") and not privat_verdacht(prompt, self.flags_dir):
                entwurf = self.mund(prompt)
                self.stats["entwurf" if entwurf else "entwurf_verworfen"] += 1
            z = ["ROUTE %s%s" % (r["entscheid"], " (%s)" % r["grund"] if r["grund"] else ""), "KLASSE " + r["klasse"]]
            if r["grund"] == "zahlen":
                z.append("ZAHLENFRAGE: erst das Gedaechtnis lesen (grep -ril <stichwort> ~/.claude/projects/*/memory/ inkl. projekte/), dann mit den echten Tarifen rechnen; Lehrbuchzahlen sind falsch")
            if r["geld"]:
                z.append("GELD: nichts ausfuehren, nur ansehen; Freigabe nur von Andreas selbst im Chat")
            if entwurf:
                z.append("ENTWURF (Gratis-Mund, ungeprueft): " + entwurf["antwort"][:DRAFT_LINE] + ("~" if len(entwurf["antwort"]) > DRAFT_LINE else ""))
            return dict(r, entwurf=entwurf, line=" | ".join(z))
        except Exception:                               # noqa: BLE001
            return empty


def main(argv):
    import json
    if len(argv) > 2 and argv[1] == "route":
        print(json.dumps(route(" ".join(argv[2:])), ensure_ascii=False))
        return 0
    print("usage: mgd_vorraum.py route <text>")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main(sys.argv))
