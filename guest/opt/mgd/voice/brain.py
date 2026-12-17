"""Voice brain: classification, intent, and owner-gated action router (stdlib only)."""
import re


FORBIDDEN_PATTERNS = [
    r"\b(überweis|transfer|send money|pay|bezahlen|kaufe|kaufen|buy|purchase|bitcoin|crypto|kryptowähr)",
    r"\b(sende|send|schicke|verschicke|mail|email|posten|post)\b.*\b(an|to)\b",
    r"\b(änder|ändere|change|modify|systemeinstellung|setting|firewall|config)\b",
]
# never by voice, not even confirmed: formatting and deleting/wiping system files. The brain opens the folder instead and the user does it by hand.
SYSTEM_DELETE_PATTERNS = [
    r"\b(formatier\w*|format|reformat|mkfs|wipe|wipen|partition\w*|festplatte|laufwerk|disk|drive)\b.*\b(festplatte|laufwerk|disk|drive|partition\w*|system\w*|platte|usb|stick|ssd|c:)\b|\bformatier\w*\b|\bformat (the|my|this|a)? ?(disk|drive|partition|hard)",
    r"\b(lösche|löschen|loesche|delete|remove|erase|wipe|rm)\b.*(\bsystem\w*|/etc\b|/usr\b|/boot\b|/bin\b|/lib\b|/var\b|/sys\b|/proc\b|\bwindows\b|\bbootloader\b|\bkernel\b|system32)",
]
# real deletion of the user's own data: allowed, but only after two separate yes answers
SENSITIVE_PATTERNS = [
    r"\b(lösche|löschen|loesche|entferne|entfernen|delete|remove|erase|trash|verwerfe|überschreib\w*|overwrite|drop)\b",
]
DE_HINT = set("ich du der die das und nicht ist ein eine bitte mach mache öffne lösche starte kannst kann wir sie mir mich dir den dem zu für mit auf wie was warum wo ja nein doch hallo danke jetzt noch auch aber oder dass wenn schon".split())
EN_HINT = set("i you the and not is a an please do open delete start can could we they me my your to for with on how what why where yes no hello thanks now also but or that if already it this are was have has".split())
SAY = {
    "de": {
        "forbidden": "Das darf ich nicht.",
        "done": "Erledigt.", "cancelled": "Abbruch.",
        "again": "Sag 'ja' zum Ausführen oder 'nein' zum Abbrechen.",
        "owner": "Gabriel holt dich für Aktionen ab.",
        "ask1": "Soll ich '{t}' ausführen?",
        "ask2a": "Das löscht Daten. Soll ich '{t}' wirklich ausführen?",
        "ask2b": "Ganz sicher? Das lässt sich nicht rückgängig machen. Zweite Bestätigung: ja oder nein?",
        "system": "Formatieren und Systemdateien löschen mache ich nicht. Ich öffne dir stattdessen den Ordner, dort kannst du es selbst entscheiden.",
    },
    "en": {
        "forbidden": "I'm not allowed to do that.",
        "done": "Done.", "cancelled": "Cancelled.",
        "again": "Say 'yes' to run it or 'no' to cancel.",
        "owner": "Gabriel will pick you up for actions.",
        "ask1": "Shall I run '{t}'?",
        "ask2a": "This deletes data. Do you really want me to run '{t}'?",
        "ask2b": "Absolutely sure? This cannot be undone. Second confirmation: yes or no?",
        "system": "I won't format or delete system files. I'll open the folder for you instead, so you can decide yourself.",
    },
}
YES = ("ja", "yes", "ok", "okay", "jo", "klar", "yep", "yeah", "sure", "genau", "mach das", "do it")
NO = ("nein", "no", "abbrechen", "cancel", "stopp", "stop", "nope", "lieber nicht")


def lang_of(text: str, default: str = "de") -> str:
    """'de' or 'en' by stop-word count; no signal -> default (the language of the last turn)."""
    w = re.findall(r"[a-zäöüß]+", (text or "").lower())
    de = sum(x in DE_HINT for x in w) + 2 * sum(any(c in x for c in "äöüß") for x in w)
    en = sum(x in EN_HINT for x in w)
    if de == en:
        return default
    return "en" if en > de else "de"


def classify(text: str) -> dict:
    """Classify text into class and tier."""
    t = text.lower()
    if re.search(r"\b(schreib|schreibe|code|funktion|function|programm|script|implement|prime|primzahl)", t):
        return {"class": "code", "tier": "strong"}
    if re.search(r"\b(was ist|berechne|rechne|mal|plus|minus|geteilt|wurzel|sqrt|math|rechnung|calculate)", t):
        return {"class": "reason", "tier": "strong"}
    if re.search(r"\b(such|suche|search|google|internet|web|wetter|weather|lookup|finden|find)\b", t):
        return {"class": "tool", "tier": "strong"}
    if re.search(r"\b(fasse|zusammen|summary|summarize|lang|long|dokument|document|seite|page|zwanzig|20)\b", t):
        return {"class": "long", "tier": "strong"}
    return {"class": "chat", "tier": "fast"}


def intent(text: str) -> str:
    """talk | action | sensitive (needs two yes) | system_delete (never run, folder is opened) | forbidden."""
    t = text.lower()
    for pat in SYSTEM_DELETE_PATTERNS:
        if re.search(pat, t):
            return "system_delete"
    for pat in FORBIDDEN_PATTERNS:
        if re.search(pat, t):
            return "forbidden"
    for pat in SENSITIVE_PATTERNS:
        if re.search(pat, t):
            return "sensitive"
    if re.search(r"\b(starte|start|öffne|open|mach|mache|führe|ausführen|run|execute|launch|erstelle|erzeuge|lege|installiere|kopiere|verschiebe|speichere|schließe|beende|create|install|copy|move|save|close)\b", t):
        return "action"
    return "talk"


class Brain:
    def __init__(self, fast, strong, runner, opener=None):
        self.fast = fast
        self.strong = strong
        self.runner = runner
        self.opener = opener          # opener(text): opens the folder for a refused system delete/format; optional
        self._pending_action = None
        self._pending_text = None
        self._need = 1                # yes answers still needed for the pending action
        self.lang = "de"              # follows the user's language, can change mid-conversation

    def _r(self, key, status, ran=False, **kw):
        return {"text": SAY[self.lang][key].format(**kw), "tier": "fast", "filler": False, "status": status, "ran": ran}

    def _clear(self):
        self._pending_action = self._pending_text = None
        self._need = 1

    def reply(self, text: str, speaker: dict, ctx=None) -> dict:
        self.lang = lang_of(text, self.lang)
        cl = classify(text)
        tier = cl["tier"]
        it = intent(text)
        low = text.strip().lower().rstrip(".!?")

        is_owner_verified = (
            speaker.get("role") == "owner" and speaker.get("face_verified") is True
        )
        if speaker.get("source") == "media":
            return {"text": "", "tier": "fast", "filler": False, "status": "media_ignored", "ran": False}

        if it == "forbidden":
            return self._r("forbidden", "chat_only")

        if it == "system_delete":
            self._clear()
            if self.opener:
                try:
                    self.opener(text)
                except Exception:
                    pass
            return self._r("system", "chat_only")

        if self._pending_action is not None:
            if low in YES:
                self._need -= 1
                if self._need > 0:
                    return self._r("ask2b", "confirm")
                act = self._pending_action
                self._clear()
                self.runner(act)
                return self._r("done", "done", ran=True)
            if low in NO:
                self._clear()
                return self._r("cancelled", "cancelled")
            if it not in ("action", "sensitive"):
                return self._r("again", "confirm")
            self._clear()    # a new action replaces the pending one and starts its own confirmation

        if it in ("action", "sensitive"):
            if not is_owner_verified:
                return self._r("owner", "needs_owner")
            self._pending_action = self._pending_text = text
            self._need = 2 if it == "sensitive" else 1
            return self._r("ask2a" if it == "sensitive" else "ask1", "confirm", t=text)

        if tier == "fast":
            res = self.fast(text, ctx)
            if res.get("confidence", 1.0) < 0.5:
                res = self.strong(text, ctx)
                return {
                    "text": res["text"],
                    "tier": "strong",
                    "filler": True,
                    "status": "answered",
                    "ran": False,
                }
            return {
                "text": res["text"],
                "tier": "fast",
                "filler": False,
                "status": "answered",
                "ran": False,
            }

        res = self.strong(text, ctx)
        return {
            "text": res["text"],
            "tier": "strong",
            "filler": True,
            "status": "answered",
            "ran": False,
        }
