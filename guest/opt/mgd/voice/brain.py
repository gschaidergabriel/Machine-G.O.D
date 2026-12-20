"""Voice brain: classification, intent, and owner-gated action router (stdlib only)."""
import re


FORBIDDEN_PATTERNS = [
    r"\b(überweis|transfer|send money|pay|bezahlen|kaufe|kaufen|buy|purchase|bitcoin|crypto|kryptowähr)",
    r"\b(lösche|löschen|delete|remove|erase|wipe|format).*\b(datei|file|daten|data|home|verzeichnis|directory|database|db|produktion)",
    r"\b(sende|send|schicke|verschicke|mail|email|posten|post)\b.*\b(an|to)\b",
    r"\b(änder|ändere|change|modify|systemeinstellung|setting|firewall|config)\b",
]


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
    """Determine intent: talk, action, or forbidden."""
    t = text.lower()
    for pat in FORBIDDEN_PATTERNS:
        if re.search(pat, t):
            return "forbidden"
    if re.search(r"\b(starte|start|öffne|open|mach|mache|führe|ausführen|run|execute|launch|erstelle|erzeuge|lege|installiere|kopiere|verschiebe|speichere|schließe|beende|create|install|copy|move|save|close)\b", t):
        return "action"
    return "talk"


class Brain:
    def __init__(self, fast, strong, runner):
        self.fast = fast
        self.strong = strong
        self.runner = runner
        self._pending_action = None
        self._pending_text = None

    def reply(self, text: str, speaker: dict, ctx=None) -> dict:
        cl = classify(text)
        tier = cl["tier"]
        cls = cl["class"]
        it = intent(text)

        is_owner_verified = (
            speaker.get("role") == "owner" and speaker.get("face_verified") is True
        )
        is_media = speaker.get("source") == "media"

        if is_media:
            return {
                "text": "",
                "tier": "fast",
                "filler": False,
                "status": "media_ignored",
                "ran": False,
            }

        if it == "forbidden":
            return {
                "text": "Das darf ich nicht.",
                "tier": "fast",
                "filler": False,
                "status": "chat_only",
                "ran": False,
            }

        # Handle pending action confirmation
        if self._pending_action is not None:
            if text.strip().lower() in ("ja", "yes", "ok", "okay"):
                self.runner(self._pending_action)
                self._pending_action = None
                self._pending_text = None
                return {
                    "text": "Erledigt.",
                    "tier": "fast",
                    "filler": False,
                    "status": "done",
                    "ran": True,
                }
            if text.strip().lower() in ("nein", "no", "abbrechen", "cancel"):
                self._pending_action = None
                self._pending_text = None
                return {
                    "text": "Abbruch.",
                    "tier": "fast",
                    "filler": False,
                    "status": "cancelled",
                    "ran": False,
                }
            return {
                "text": "Sag 'ja' zum Ausführen oder 'nein' zum Abbrechen.",
                "tier": "fast",
                "filler": False,
                "status": "confirm",
                "ran": False,
            }

        if it == "action":
            if not is_owner_verified:
                return {
                    "text": "Gabriel holt dich für Aktionen ab.",
                    "tier": "fast",
                    "filler": False,
                    "status": "needs_owner",
                    "ran": False,
                }
            if self._pending_action is None:
                self._pending_action = text
                self._pending_text = text
                return {
                    "text": f"Soll ich '{text}' ausführen?",
                    "tier": "fast",
                    "filler": False,
                    "status": "confirm",
                    "ran": False,
                }
            if text.strip().lower() in ("ja", "yes", "ok", "okay"):
                self.runner(self._pending_action)
                self._pending_action = None
                self._pending_text = None
                return {
                    "text": "Erledigt.",
                    "tier": "fast",
                    "filler": False,
                    "status": "done",
                    "ran": True,
                }
            if text.strip().lower() in ("nein", "no", "abbrechen", "cancel"):
                self._pending_action = None
                self._pending_text = None
                return {
                    "text": "Abbruch.",
                    "tier": "fast",
                    "filler": False,
                    "status": "cancelled",
                    "ran": False,
                }
            return {
                "text": "Sag 'ja' zum Ausführen oder 'nein' zum Abbrechen.",
                "tier": "fast",
                "filler": False,
                "status": "confirm",
                "ran": False,
            }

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
