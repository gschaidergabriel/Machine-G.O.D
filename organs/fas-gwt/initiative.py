"""Endogenous initiative: the organ's own state changes start work by themselves.

Polls the organ /status. On a meaningful change (new terminal verdict or a changed set of failing
world checks) it starts a read-only diagnosis by the free pool, a reflection turn of Machine God,
and records both in unified.db table mg_initiative. It never repairs, deletes, restarts or sends
anything off the laptop. Caps per day; kill file stops everything.
"""
import copy, json, os, re, sqlite3, subprocess, time, urllib.request

DIAG_PER_DAY = 6
REFLECT_PER_DAY = 12
POLL_S = 15
REFIRE_BASE_S = 1800   # an unresolved state is looked at again after 30 min, then 1 h, 2 h ... (doubling)
REFIRE_CAP_S = 21600   # ... never rarer than every 6 h
DB = os.environ.get("MG_INITIATIVE_DB", os.path.expanduser("~/.local/share/agentzero/unified.db"))
KILL = os.path.expanduser("~/.local/share/machine-god/INITIATIVE_OFF")
STATE = os.path.expanduser("~/.local/share/machine-god/initiative.json")
ORGAN = "http://127.0.0.1:8482"
TERMINAL = {"STABLE", "STALLED", "BUDGET_EXHAUSTED", "CYCLE"}
MG = os.environ.get("MG_ROOT", os.path.expanduser("~/mgd-stage/from-vps/machine-god/0.1.3"))  # Machine God install with grid/cli.js


def fresh_state():
    return {"verdict": None, "failing": [], "day": None, "diag": 0, "reflect": 0, "next_at": None, "refires": 0}


def load_state(raw):
    """Old state files lack the newer keys: keep their values, fill the rest with defaults."""
    if not isinstance(raw, dict) or not {"verdict", "failing", "day", "diag", "reflect"} <= set(raw):
        return fresh_state()
    return {**fresh_state(), **raw}


def decide(state, status, now):
    if not isinstance(status, dict) or not isinstance(status.get("eca"), dict) \
            or "verdict" not in status["eca"] or not isinstance(status.get("world"), dict):
        return [], state
    s = copy.deepcopy(state)
    day = int(now // 86400)
    if day != s["day"]:
        s.update(day=day, diag=0, reflect=0)
    verdict = status["eca"]["verdict"]
    failing = sorted(status["world"].get("failing") or [])
    if verdict not in TERMINAL:
        return [], s
    if (verdict, failing) == (s["verdict"], s["failing"]):
        return _refire(s, verdict, failing, now)
    acts = []
    for t in failing:
        if t not in s["failing"] and s["diag"] < DIAG_PER_DAY:
            acts.append(("diagnose", t)); s["diag"] += 1
    acts += [("resolved", t) for t in s["failing"] if t not in failing]
    if s["reflect"] < REFLECT_PER_DAY:
        acts.append(("reflect", verdict)); s["reflect"] += 1
    s["verdict"], s["failing"] = verdict, failing
    s["next_at"], s["refires"] = now + REFIRE_BASE_S, 0
    return acts, s


def _refire(s, verdict, failing, now):
    """Same state as last time. A state that is still unresolved (not STABLE, or checks still failing)
    is not allowed to be forgotten: it is looked at again on a doubling backoff, inside the daily caps."""
    unresolved = verdict != "STABLE" or bool(failing)
    if not unresolved or s.get("next_at") is None or now < s["next_at"]:
        return [], s
    acts = []
    if failing and s["diag"] < DIAG_PER_DAY:
        acts.append(("diagnose", failing[s["refires"] % len(failing)])); s["diag"] += 1
    if s["reflect"] < REFLECT_PER_DAY:
        acts.append(("reflect", verdict)); s["reflect"] += 1
    s["refires"] += 1
    s["next_at"] = now + min(REFIRE_BASE_S * 2 ** s["refires"], REFIRE_CAP_S)
    return acts, s


def redact(text):
    text = re.sub(r"Bearer\s+\S+", "Bearer [REDACTED]", text)
    text = re.sub(r"(?i)\b(api_key|key|token|secret|password)(\s*[:=]\s*)\S+", r"\1\2[REDACTED]", text)
    text = re.sub(r"sk-[A-Za-z0-9_-]{16,}", "[REDACTED]", text)
    return re.sub(r"[A-Za-z0-9+/=_-]{24,}", lambda m: "[REDACTED]" if re.search(r"\d", m.group()) else m.group(), text)


def collect(token, run=subprocess.run):
    cmds = []
    if token.startswith("units_failed:"):
        unit = token.split(":", 1)[1]
        if re.fullmatch(r"[A-Za-z0-9_.@-]{1,80}", unit):
            cmds += [["systemctl", "--user", "status", "--no-pager", "-n", "0", unit],
                     ["journalctl", "--user", "-u", unit, "-n", "30", "--no-pager"]]
    cmds += [["df", "-h", "/"], ["free", "-m"]]
    out = []
    for c in cmds:
        try:
            out.append("$ " + " ".join(c) + "\n" + run(c, capture_output=True, text=True, timeout=10).stdout)
        except Exception:
            out.append(" ".join(c) + ": error")
    return redact("\n".join(out))[:6000]


def step(state, status, now, *, db=DB, kill=KILL, ask, reflect, run=subprocess.run, notify=None):
    if os.path.exists(kill):
        return state
    actions, new = decide(state, status, now)
    c = sqlite3.connect(db, timeout=10)
    c.execute("CREATE TABLE IF NOT EXISTS mg_initiative(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL,"
              " kind TEXT NOT NULL, key TEXT, verdict TEXT, text TEXT)")
    c.commit(); c.close()
    verdict = new["verdict"]

    def row(kind, key, text):
        c = sqlite3.connect(db, timeout=10)
        c.execute("INSERT INTO mg_initiative(ts, kind, key, verdict, text) VALUES (?,?,?,?,?)",
                  (now, kind, key, verdict, text[:4000]))
        c.commit(); c.close()

    for kind, arg in actions:
        if kind == "diagnose":
            prompt = ("Read-only diagnosis. A watchdog on this laptop reports the check '" + arg + "' as failing. Facts:\n"
                      + collect(arg, run) + "\nIn at most 8 short lines: the most likely cause, and the exact next step"
                      " a human should take. Do not invent facts not shown.")
            try:
                text = ask(prompt)
            except Exception as e:
                text = "ERROR: " + str(e)[:200]
            row("diagnose", arg, text)
            if notify:
                notify(f"Machine God: {arg} failing - diagnosis recorded")
        elif kind == "resolved":
            row("resolved", arg, "check no longer failing")
            if notify:
                notify(f"Machine God: {arg} resolved")
        elif kind == "reflect":
            try:
                text = reflect(arg)
            except Exception as e:
                text = "ERROR: " + str(e)[:200]
            row("reflect", None, text)
    return new


def ask_pool(prompt):
    r = subprocess.run(["bash", os.path.expanduser("~/.config/frank_vault/ask.sh"), prompt],
                       capture_output=True, text=True, timeout=120)
    if not r.stdout.strip():
        raise RuntimeError(r.stderr[:200])
    return r.stdout.strip()


def reflect_mg(verdict):
    q = (f"Endogenous turn (no human asked). Your organ just reached {verdict}. Using only the Situation block: "
         "what changed, what is your situation now, and what can and cannot you do about it? At most 5 lines.")
    env = dict(os.environ, MG_POOL_KEY_FILE=os.path.expanduser("~/.config/frank_vault/omnipool.key"))
    r = subprocess.run([MG + "/machine-god-bridge-bun", MG + "/grid/cli.js", "ask", "--no-learn", q],
                       capture_output=True, text=True, timeout=180, env=env)
    if not r.stdout.strip():
        raise RuntimeError(r.stderr[:200])
    return r.stdout.strip()


def notify_desktop(text):
    try:
        subprocess.run(["notify-send", "Machine God", text], timeout=5)
    except Exception:
        pass


def fetch_status():
    try:
        with urllib.request.urlopen(ORGAN + "/status", timeout=3) as r:
            return json.load(r)
    except Exception:
        return None


def main():
    try:
        s = load_state(json.load(open(STATE)))
    except Exception:
        s = fresh_state()
    while True:
        try:
            s = step(s, fetch_status(), time.time(), ask=ask_pool, reflect=reflect_mg, notify=notify_desktop)
            tmp = STATE + ".tmp"
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                json.dump(s, f)
            os.replace(tmp, STATE)
        except Exception:
            pass
        time.sleep(POLL_S)


if __name__ == "__main__":
    main()
