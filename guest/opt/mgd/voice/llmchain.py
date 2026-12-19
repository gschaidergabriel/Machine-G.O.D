"""Model chain for the live voice: Grok first, then small free models, last resort Haiku.
Every step that fails leaves a reason (what happened and why); the caller says it out loud and the chain tries to heal what it can
(e.g. the Grok gateway is installed but not running -> start it once). Stdlib only; all network/process calls are injectable for tests.
  run_chain(prompt, steps=None) -> {"text": str, "model": str, "notes": [str], "failed": [(model, reason)]}
Never prints keys, never puts the prompt into an error text."""
import json
import os
import subprocess
import time
import urllib.error
import urllib.request

OMNI = os.environ.get("OMNIPOOL_URL", "http://127.0.0.1:8799")
GROK = os.environ.get("MGD_GROK_URL", "http://127.0.0.1:8810")
KEYFILE = os.path.expanduser("~/.config/frank_vault/omnipool.key")
SMALL = ["nvidia/nvidia/nemotron-3.5-bolt-e4b", "omnipool-smallh", "omnipool-auto"]   # the direct fast model first: smallH queues under load
HAIKU_CMD = ["claude", "-p", "--model", "haiku", "--setting-sources", "project", "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}', "--disable-slash-commands"]
HEAL_EVERY = 600.0
_last_heal = [0.0]


def _key(path=KEYFILE):
    try:
        return open(path).read().strip()
    except OSError:
        return ""


def _chat(base, model, prompt, timeout, headers):
    body = json.dumps({"model": model, "messages": [{"role": "user", "content": prompt}], "max_tokens": 220}).encode()
    req = urllib.request.Request(base + "/v1/chat/completions", body, dict({"Content-Type": "application/json"}, **headers))
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = json.load(r)
    text = (d["choices"][0]["message"]["content"] or "").strip()
    if not text:
        raise ValueError("leere Antwort")
    return text


def short(model):
    """Spoken label of a model id."""
    return {"omnipool-smallh": "smallH", "nvidia/nvidia/nemotron-3.5-bolt-e4b": "Nemotron Bolt", "omnipool-auto": "Auto"}.get(model, model.split("/")[-1])


def why(exc, load=None):
    """Human reason for a failure, no secrets, no prompt text."""
    if isinstance(exc, (TimeoutError, subprocess.TimeoutExpired)) or "timed out" in str(exc):
        return "zu langsam" + (", Last %.0f" % load if load and load > 12 else "")
    if isinstance(exc, urllib.error.HTTPError):
        return {401: "Schluessel abgelehnt", 403: "Zugriff verweigert", 404: "Modell unbekannt", 429: "Limit erreicht"}.get(exc.code, "HTTP %d" % exc.code)
    if isinstance(exc, (ConnectionError, urllib.error.URLError)):
        return "Dienst nicht erreichbar"
    return "Fehler " + type(exc).__name__   # never the exception text: it may carry prompt content


def heal_grok(post=None, now=time.time):
    """Grok gateway installed but not running: start it once per HEAL_EVERY. Returns a note or ''. Missing account is not fixable here."""
    if now() - _last_heal[0] < HEAL_EVERY:
        return ""
    _last_heal[0] = now()
    post = post or _omni_post
    try:
        st = json.loads(post("/api/grok/status"))
        if not st.get("installiert"):
            return "Grok ist nicht installiert."
        if st.get("laeuft") and st.get("gesund"):
            return ""
        if not st.get("laeuft"):
            post("/api/grok/start", b"{}")
            return "Grok-Dienst war aus, ich habe ihn gestartet."
        return "Grok laeuft, ist aber nicht gesund."
    except Exception as e:   # noqa: BLE001 - diagnosis must never break a turn
        return "Grok-Dienst nicht erreichbar (%s)." % why(e)


def _omni_post(path, data=None):
    req = urllib.request.Request(OMNI + path, data, {"X-Omnipool": "1", "Authorization": "Bearer " + _key(), "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=6) as r:
        return r.read().decode()


def default_steps():
    gk = os.environ.get("GROK2API_KEY1", "")
    try:   # the gateway key lives in the omnipool custom key file
        for ln in open(os.path.expanduser("~/.local/share/omnipool/keys-custom.env")):
            if ln.startswith("GROK2API_KEY1="):
                gk = ln.split("=", 1)[1].strip().strip('"\'')
    except OSError:
        pass
    steps = [("grok", 9, lambda p, t: _chat(GROK, "grok-4", p, t, {"Authorization": "Bearer " + gk}))]
    for m in SMALL[:2]:
        steps.append((m, 12, lambda p, t, m=m: _chat(OMNI, m, p, t, {"X-Omnipool": "1", "Authorization": "Bearer " + _key()})))

    def haiku(p, t):
        r = subprocess.run(HAIKU_CMD + [p], capture_output=True, text=True, timeout=t, cwd="/tmp")
        out = r.stdout.strip()
        if r.returncode != 0 or not out:
            raise ValueError("kein Ergebnis")
        return out
    steps.append(("haiku", 40, haiku))
    return steps


def run_chain(prompt, steps=None, load=None, heal=heal_grok):
    steps = steps or default_steps()
    failed, notes = [], []
    for model, to, fn in steps:
        try:
            text = fn(prompt, to)
            if failed:
                notes.append(("Ausgefallen: " + ", ".join("%s (%s)" % (short(f[0]), f[1]) for f in failed) + ". Es antwortet " + short(model) + ".") if model != "haiku" else
                             ("Grok und die kleinen Modelle haben nicht geantwortet (" + "; ".join("%s: %s" % (short(f[0]), f[1]) for f in failed) + "). Haiku uebernimmt."))
            return {"text": text, "model": model, "notes": notes, "failed": failed}
        except Exception as e:   # noqa: BLE001 - any failure moves to the next model
            reason = why(e, load)
            if model == "grok" and isinstance(e, urllib.error.HTTPError) and e.code in (401, 404, 503):
                reason = "kein Grok-Konto verbunden, Anmeldung noetig"   # gateway healthy but 0 accounts/models: only the owner can log in
            failed.append((model, reason))
            if model == "grok":
                h = heal()
                if h:
                    notes.append(h)
    return {"text": "", "model": "", "notes": ["Kein Modell hat geantwortet: " + "; ".join("%s: %s" % (short(f[0]), f[1]) for f in failed) + "."], "failed": failed}
