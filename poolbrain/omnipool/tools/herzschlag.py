#!/usr/bin/env python3
"""herzschlag: measures the omnipool smallH enforcement every 60 s (systemd timer) and on demand. `herzschlag.py CHECK` exits 0 + prints 'OK <name>' only if the evidence holds.
Checks: wissen stream x429 verdict bypass timer ; no arg writes HERZSCHLAG.json (+ OFFEN file while anything is unmet). Never prints key values."""
import json, os, sqlite3, subprocess, sys, time, urllib.request
H = os.path.expanduser("~"); D = H + "/.local/share/omnipool"
K = open(H + "/.config/frank_vault/omnipool.key").read().strip()

def get(path):
    return json.load(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8799" + path, headers={"Authorization": "Bearer " + K, "X-Omnipool": "1"}), timeout=20))

def chat(path, body):
    rq = urllib.request.Request("http://127.0.0.1:8799" + path, json.dumps(body).encode(), {"Authorization": "Bearer " + K, "X-Omnipool": "1", "Content-Type": "application/json"})
    r = urllib.request.urlopen(rq, timeout=120)
    return r.headers, r.read().decode()

def c_wissen():
    chat("/v1/chat/completions", {"model": "omnipool-auto", "messages": [{"role": "user", "content": "omnipool key warden rotation"}], "max_tokens": 5})
    w = get("/api/smallh")["wissen"]; return w["hits"] > 0, "hits=%d err=%d" % (w["hits"], w["err"])

def c_stream():
    h, t = chat("/v1/chat/completions", {"model": "omnipool-auto", "stream": True, "messages": [{"role": "user", "content": "say pong"}], "max_tokens": 10})
    return "[DONE]" in t and h.get("X-Smallh-Tries") is not None and h.get("X-Smallh-Role") is not None, "tries=%s role=%s" % (h.get("X-Smallh-Tries"), h.get("X-Smallh-Role"))

def c_x():
    h, _ = chat("/x/nvidia/v1/chat/completions", {"model": "nvidia/nemotron-3-ultra-550b-a55b", "messages": [{"role": "user", "content": "say pong"}], "max_tokens": 10})
    z = get("/api/smallh")["zwang"]; return h.get("X-Smallh-Role") is not None and z.get("x_forced", 0) >= 1, "x_forced=%s" % z.get("x_forced")

def c_x429():
    ks = get("/api/keys")["keys"]; n = sum(k["r429"] for k in ks)
    return n >= 1, "r429_total=%d" % n

def c_verdict():
    c = sqlite3.connect(D + "/omnipool.db"); n = c.execute("SELECT count(*) FROM ereignis WHERE art='schluessel' AND text LIKE 'AI %'").fetchone()[0]
    return n >= 1, "ai_verdicts=%d" % n

def c_bypass():
    r = subprocess.run([sys.executable, D + "/tools/bypass_check.py", "--runtime", "--roots", H + "/.config/frank_vault," + H + "/.local/bin," + H + "/powercontext-pilot," + H + "/.config/crush," + H + "/.claude/star/vorraum"], capture_output=True, text=True, timeout=300)
    return r.returncode == 0, r.stdout.strip().splitlines()[-1] if r.stdout.strip() else "no output"

def c_timer():
    r = subprocess.run(["systemctl", "--user", "is-active", "omnipool-herzschlag.timer"], capture_output=True, text=True)
    return r.stdout.strip() == "active", r.stdout.strip()

CHECKS = {"wissen": c_wissen, "stream": c_stream, "x": c_x, "x429": c_x429, "verdict": c_verdict, "bypass": c_bypass, "timer": c_timer}

if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] in CHECKS:
        try: ok, info = CHECKS[a[0]]()
        except Exception as e: ok, info = False, "%s: %s" % (type(e).__name__, str(e)[:80])
        print(("OK " if ok else "UNMET ") + a[0] + " " + info); sys.exit(0 if ok else 1)
    res = {}
    for n, f in CHECKS.items():
        if n == "bypass": continue                                  # slow: only on demand
        try: ok, info = f()
        except Exception as e: ok, info = False, "%s: %s" % (type(e).__name__, str(e)[:80])
        res[n] = {"ok": ok, "info": info}
    res["ts"] = time.time()
    open(D + "/HERZSCHLAG.json", "w").write(json.dumps(res, indent=1))
    miss = [n for n, v in res.items() if isinstance(v, dict) and not v["ok"]]
    off = D + "/OFFEN"
    if miss: open(off, "w").write("unmet: " + ",".join(miss) + "\n")
    elif os.path.exists(off): os.remove(off)
    print("unmet:", miss or "none")
