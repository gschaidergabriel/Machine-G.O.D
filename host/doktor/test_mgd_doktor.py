#!/usr/bin/env python3
"""Acceptance checks for mgd_doktor.py (the smallH repair from OUTSIDE the VM). Standalone (prints {check: [PASS|FAIL, detail]}); a fake host (no VM, no network, no qemu, no Telegram).
Spec: docs/umzug/immun-komplett.md Teil B. The checks pin: allowlist only, rate limits, shadow by default, never automatic image/rollback/sync, one message per event, smallH answer = data,
code edits on a copy, persona frozen, coordination with mgd-vm-wache through the shared marker, kill file, no secret in DB/tickets/prompts."""
import hashlib, hmac, json, os, sys, tempfile, time, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True
import mgd_doktor as D  # noqa: E402

TMP = tempfile.mkdtemp(prefix="doktor-test-")
SECRET = "sk-" + "Zy9Xw8Vu7Ts6Rq5Po4Nm3"
DBTOKEN = "d" * 48


class Fake(D.Host):
    def __init__(self, name):
        self.root = os.path.join(TMP, name, "repo")
        self.mgd_home = os.path.join(TMP, name, "mgd")
        for sub in ("guest/opt/mgd", "bin"):
            os.makedirs(os.path.join(self.root, sub), exist_ok=True)
        os.makedirs(os.path.join(self.mgd_home, "eos", "run"), exist_ok=True)
        os.makedirs(os.path.join(self.mgd_home, "secret"), exist_ok=True)
        open(os.path.join(self.mgd_home, "secret", "db.token"), "w").write(DBTOKEN)
        open(os.path.join(self.mgd_home, "secret", "omni.key"), "w").write(SECRET)
        open(os.path.join(self.root, "guest/opt/mgd/gwt_immune_persona.txt"), "w").write("You are smallH, always the same.")
        self.t = 1_800_000_000.0
        self.vm = True
        self.gui = {"code": 200, "j": {"vm": "entityos", "omnibrain": True}}
        self.immun = {"code": 200, "j": healthy_immun(self.t)}
        self.alt = {"code": 200, "j": {"ts": self.t, "dienste": {}}}
        self.ports = {p: True for p in list(D.BRUECKEN.values()) + [8799]}
        self.calls, self.sent, self.posts = [], [], []
        self.console = ""
        self.runrc = {}
        self.disk, self.mem, self.load = 500.0, 8000, 1.0
        self.files = {}

    def now(self):
        return self.t

    def adv(self, s):
        self.t += s
        for k in ("immun",):
            j = self.immun["j"]
            if isinstance(j, dict) and "ts" in j and not j.get("_frozen"):
                j["ts"] = self.t

    def vm_running(self):
        return self.vm

    def http(self, method, url, body=None, headers=None, timeout=5):
        if method == "POST":
            self.posts.append((url, body, dict(headers or {})))
            return 200, {"queued": True}
        if url.endswith("/health"):
            return self.gui["code"], self.gui["j"]
        if url.endswith("/api/immun"):
            return self.immun["code"], self.immun["j"]
        if url.endswith("/api/immune"):
            return self.alt["code"], self.alt["j"]
        return None, None

    def tcp(self, port):
        return self.ports.get(port, False)

    def run(self, cmd, timeout=240):
        if cmd and (cmd[0] == sys.executable or cmd[0] == "nice"):
            return super().run(cmd, timeout)              # compile and test commands of the code-edit check really run
        self.calls.append(" ".join(cmd))
        if cmd and cmd[0] == "bash" and len(cmd) > 2 and cmd[2] == "down":
            open(os.path.join(self.mgd_home, "vm.aus"), "w").close()
        key = next((k for k in self.runrc if k in " ".join(cmd)), None)
        rc = self.runrc[key] if key else 0
        if cmd and cmd[0] == "bash" and len(cmd) > 2 and cmd[2] == "up" and rc == 0:
            try:
                os.remove(os.path.join(self.mgd_home, "vm.aus"))      # the real `mgd up` removes the flag only when it succeeds
            except OSError:
                pass
        return rc, ""

    def read(self, path, n=65536, tail=True):
        if path.endswith("console.log"):
            return self.console
        return super().read(path, n, tail)

    def mtime(self, p):
        return super().mtime(p)

    def exists(self, p):
        return os.path.exists(p)

    def load1(self):
        return self.load

    def mem_avail_mb(self):
        return self.mem

    def disk_free_gb(self, path):
        return self.disk

    def send_telegram(self, text):
        self.sent.append(text)
        return True


def healthy_immun(t):
    return {"schema": "MGD_IMMUN/v1", "ampel": "gruen", "ts": t, "alter_s": 1.0, "mode": "shadow", "pruefer": {n: {"status": "ok", "detail": "fein", "bestaetigt": False, "seit": t} for n in
            ("dienste", "mounts", "datenbank", "gwt_immune", "immune_supervisor", "gui", "omni")}, "offen": [], "meldungen": [], "ruf": None, "doktor": {"ts": None}}


def mk(name, armed=False, code=False):
    h = Fake(name)
    d = os.path.join(TMP, name, "doktor")
    os.makedirs(d, exist_ok=True)
    if armed:
        open(os.path.join(d, "ARMED"), "w").close()
    if code:
        open(os.path.join(d, "ARMED_CODE"), "w").close()
    D.NEUSTART_TS = os.path.join(h.mgd_home, "neustart.ts")
    return D.Doktor(host=h, d=d), h


def run_cycles(dk, h, n, step=60):
    out = None
    for _ in range(n):
        out = dk.zyklus()
        h.adv(step)
    return out


# ------------------------------------------------------------------ healthy / modes
def test_healthy_vm_means_no_damage_no_message_no_action():
    dk, h = mk("ok1", armed=True)
    r = run_cycles(dk, h, 3)
    assert r["schaeden"] == [] and h.sent == [] and h.calls == [], (r, h.sent, h.calls)
    st = json.load(open(os.path.join(dk.d, "status.json")))
    assert st["ampel"] == "gruen" and st["modus"] == "scharf"


def test_shadow_is_the_default_and_only_plans():
    dk, h = mk("sh1", armed=False)
    h.gui = {"code": None, "j": None}
    run_cycles(dk, h, 16, 60)                   # 16 min of silence
    assert dk.mode() == "schatten"
    assert not any(" down" in c or c.endswith(" up") for c in h.calls), h.calls
    rows = dk.c.execute("SELECT aktion, modus FROM aktionen").fetchall()
    assert ("vm_neustart", "geplant") in rows, rows


def test_kill_file_stops_everything():
    dk, h = mk("aus1", armed=True)
    open(os.path.join(dk.d, "AUS"), "w").close()
    h.gui = {"code": None, "j": None}
    r = run_cycles(dk, h, 20, 60)
    assert r == {"modus": "aus"} and h.calls == [] and h.sent == [], (h.calls, h.sent)


# ------------------------------------------------------------------ vm restart rules
def test_silent_gui_restarts_the_vm_only_after_twelve_minutes_and_only_once():
    dk, h = mk("vm1", armed=True)
    h.gui = {"code": None, "j": None}
    run_cycles(dk, h, 10, 60)                   # 10 min: only watching
    assert not any(c.endswith(" down") for c in h.calls), h.calls
    run_cycles(dk, h, 6, 60)                    # 16 min
    downs = [c for c in h.calls if c.endswith(" down")]
    ups = [c for c in h.calls if c.endswith(" up")]
    assert len(downs) == 1 and len(ups) == 1, h.calls
    assert os.path.exists(os.path.join(h.mgd_home, "neustart.ts")), "shared marker with mgd-vm-wache"
    run_cycles(dk, h, 10, 60)
    assert len([c for c in h.calls if c.endswith(" down")]) == 1, "never again within 20 min (marker) and limit"


def test_no_restart_when_the_wache_restarted_just_now_or_is_restarting():
    dk, h = mk("vm2", armed=True)
    h.gui = {"code": None, "j": None}
    open(D.NEUSTART_TS, "w").write("%d wache\n" % (h.t + 16 * 60 - 100))    # someone (mgd-vm-wache) restarted 100 s before the GUI had been silent for 16 min
    run_cycles(dk, h, 16, 60)
    assert not any(c.endswith(" down") for c in h.calls), h.calls
    dk2, h2 = mk("vm2b", armed=True)
    h2.gui = {"code": None, "j": None}
    open(os.path.join(h2.mgd_home, "run-state"), "w").write("restarting\n")
    run_cycles(dk2, h2, 16, 60)
    assert not any(c.endswith(" down") for c in h2.calls), h2.calls


def test_deliberate_stop_flag_means_hands_off():
    dk, h = mk("vm3", armed=True)
    h.vm = False
    open(os.path.join(h.mgd_home, "vm.aus"), "w").close()
    r = run_cycles(dk, h, 30, 60)
    assert r["schaeden"] == [] and h.calls == [] and h.sent == [], (r, h.calls)


def test_vm_down_without_flag_is_left_to_the_wache_until_it_gives_up():
    dk, h = mk("vm4", armed=True)
    h.vm = False
    open(os.path.join(h.mgd_home, "run-state"), "w").write("restarting\n")
    run_cycles(dk, h, 5, 60)
    assert not any(c.endswith(" up") for c in h.calls), h.calls
    open(os.path.join(h.mgd_home, "run-state"), "w").write("gaveup\n")
    run_cycles(dk, h, 3, 60)
    ups = [c for c in h.calls if c.endswith(" up")]
    assert len(ups) == 1, h.calls
    run_cycles(dk, h, 5, 60)
    assert len([c for c in h.calls if c.endswith(" up")]) == 1, "vm_start max 1 per hour"


def test_failed_restart_removes_the_stop_flag_so_the_wache_can_retry():
    dk, h = mk("vm5", armed=True)
    h.gui = {"code": None, "j": None}
    h.runrc = {" up": 1}
    run_cycles(dk, h, 16, 60)
    assert not os.path.exists(os.path.join(h.mgd_home, "vm.aus")), "a failed `mgd up` must not leave the deliberate-stop flag behind"


# ------------------------------------------------------------------ bridges, units
def test_dead_host_bridge_is_fixed_with_mgd_up_rate_limited():
    dk, h = mk("br1", armed=True)
    h.ports[8865] = False
    run_cycles(dk, h, 3, 60)
    ups = [c for c in h.calls if c.endswith(" up")]
    assert len(ups) >= 1 and not any(c.endswith(" down") for c in h.calls), h.calls
    run_cycles(dk, h, 40, 60)
    assert len([c for c in h.calls if c.endswith(" up")]) <= 3, "max 3 per hour"


def test_dead_unit_in_the_guest_is_restarted_through_the_guest_channel_with_the_derived_token():
    dk, h = mk("un1", armed=True)
    j = h.immun["j"]
    j["pruefer"]["dienste"] = {"status": "rot", "detail": "GESTOPPT: mgd-status.service (inactive)", "bestaetigt": True, "seit": h.t}
    run_cycles(dk, h, 12, 60)
    posts = [p for p in h.posts if p[1].get("verb") == "unit_neustart"]
    assert posts and posts[0][1]["unit"] == "mgd-status.service", h.posts
    tok = hmac.new(DBTOKEN.encode(), b"mgd-doktor-v1", hashlib.sha256).hexdigest()
    assert posts[0][2].get("X-MGD-Doktor") == tok and posts[0][2].get("X-MGD") == "1"
    assert len(posts) <= 3


def test_units_outside_the_allowlist_are_never_sent():
    dk, h = mk("un2", armed=True)
    h.immun["j"]["pruefer"]["dienste"] = {"status": "rot", "detail": "GESTOPPT: sshd.service (inactive), mgd-immune.service (failed)", "bestaetigt": True, "seit": h.t}
    run_cycles(dk, h, 15, 60)
    assert not [p for p in h.posts if p[1].get("verb") == "unit_neustart"], h.posts


def test_dead_gwt_thread_restarts_the_gui_unit_after_five_minutes():
    dk, h = mk("gw1", armed=True)
    h.immun["j"]["pruefer"]["gwt_immune"] = {"status": "rot", "detail": "GWT-Immun-Thread tot oder haengt (Gleichgewicht seit 900 s nicht aktualisiert)", "bestaetigt": True, "seit": h.t}
    run_cycles(dk, h, 3, 60)
    assert not [p for p in h.posts if p[1].get("verb") == "unit_neustart"]
    run_cycles(dk, h, 6, 60)
    posts = [p for p in h.posts if p[1].get("verb") == "unit_neustart"]
    assert posts and posts[0][1]["unit"] == "mgd-gui.service", h.posts


def test_dead_immune_daemon_is_a_vm_restart_only_after_twenty_minutes():
    dk, h = mk("im1", armed=True)
    h.immun["j"]["_frozen"] = True
    h.immun["j"]["ts"] = h.t - 1000
    h.immun["j"].update(veraltet=True, alter_s=1000, ampel="unbekannt")
    run_cycles(dk, h, 18, 60)
    assert not any(c.endswith(" down") for c in h.calls), h.calls
    run_cycles(dk, h, 6, 60)
    assert any(c.endswith(" down") for c in h.calls), h.calls


def test_old_deployment_without_api_immun_falls_back_to_the_old_status():
    dk, h = mk("old1", armed=True)
    h.immun = {"code": 404, "j": None}
    h.alt = {"code": 200, "j": {"ts": h.t, "dienste": {"mgd-gui.service": "gruen"}}}
    r = run_cycles(dk, h, 3, 10)
    assert r["schaeden"] == [], r
    h.alt["j"]["ts"] = h.t - 600
    r = dk.zyklus()
    assert any(s["klasse"] == "immun_tot" for s in r["schaeden"]), r


# ------------------------------------------------------------------ never automatic: image / data / sync
def test_broken_mounts_or_console_errors_become_a_ticket_with_proposal_never_an_action():
    dk, h = mk("img1", armed=True)
    os.makedirs(os.path.join(h.mgd_home, "eos"), exist_ok=True)
    open(os.path.join(h.mgd_home, "eos", "rootfs-mgd.img.vor-welle3"), "w").write("x")
    open(os.path.join(h.mgd_home, "data.img.vor-welle3"), "w").write("x")
    h.immun["j"]["pruefer"]["mounts"] = {"status": "rot", "detail": "Brain-Platte nicht eingehaengt", "bestaetigt": True, "seit": h.t}
    h.console = "[ 12.3] EXT4-fs error (device vdb): ext4_lookup\n"
    r = run_cycles(dk, h, 5, 60)
    assert {s["klasse"] for s in r["schaeden"]} >= {"mounts_rot", "image_oder_daten_kaputt"}, r
    assert not any(c.endswith(" down") or " sync" in c or "e2fsck" in c or " mv " in c or " cp " in c for c in h.calls), h.calls
    ts = os.listdir(os.path.join(dk.d, "tickets"))
    t = [json.load(open(os.path.join(dk.d, "tickets", f))) for f in ts]
    assert any("rootfs-mgd.img.vor-welle3" in x.get("vorschlag", "") and "nie löschen" in x.get("vorschlag", "") for x in t), t
    assert dk.c.execute("SELECT count(*) FROM aktionen WHERE modus='ausgefuehrt'").fetchone()[0] == 0


def test_db_damage_proposes_the_host_mirror_and_does_nothing_itself():
    dk, h = mk("db1", armed=True)
    h.immun["j"]["pruefer"]["datenbank"] = {"status": "rot", "detail": "unified.db quick_check: kaputt", "bestaetigt": True, "seit": h.t}
    run_cycles(dk, h, 3, 60)
    t = [json.load(open(os.path.join(dk.d, "tickets", f))) for f in os.listdir(os.path.join(dk.d, "tickets"))]
    assert any("Host-Spiegel" in x.get("vorschlag", "") for x in t), t
    assert h.calls == [] and not [p for p in h.posts if p[1].get("verb") not in ("status", "antwort")], (h.calls, h.posts)


# ------------------------------------------------------------------ messages
def test_one_telegram_line_per_event_and_one_on_recovery():
    dk, h = mk("msg1", armed=False)
    h.ports[8865] = False
    run_cycles(dk, h, 10, 60)
    n1 = len([s for s in h.sent if "Bruecke" in s or "Brücke" in s])
    assert n1 == 1, h.sent
    h.ports[8865] = True
    run_cycles(dk, h, 3, 60)
    assert len([s for s in h.sent if "behoben" in s]) == 1, h.sent
    assert all(len(s) <= 300 for s in h.sent)


def test_daily_cap_with_one_summary_line():
    dk, h = mk("cap1")
    for i in range(30):
        dk.melden("k%d" % i, "Meldung %d" % i)
    assert len(h.sent) == 13 and "12" in h.sent[-1], h.sent[-2:]


def test_guest_outbox_is_forwarded_once_per_id_and_old_backlog_is_not_replayed():
    dk, h = mk("ob1")
    h.immun["j"]["meldungen"] = [{"id": 1, "ts": h.t - 99999, "key": "a", "text": "alt"}, {"id": 2, "ts": h.t - 60, "key": "okulus", "text": "Immun: okulus WARN: Organ im Fehler"}]
    run_cycles(dk, h, 3, 30)
    assert [s for s in h.sent if "okulus" in s] and not [s for s in h.sent if s.endswith("alt")], h.sent
    n = len(h.sent)
    run_cycles(dk, h, 3, 30)
    assert len(h.sent) == n, "each id once"


# ------------------------------------------------------------------ MGD calls the doctor
def test_ruf_from_inside_triggers_one_answer_and_is_handled_once():
    dk, h = mk("ruf1", armed=False)
    h.immun["j"]["ruf"] = {"ts": h.t, "nr": 3, "grund": "GUI laedt nicht, key=%s" % SECRET}
    r = dk.zyklus()
    assert any(s["klasse"] == "ruf" for s in r["schaeden"]), r
    ans = [p for p in h.posts if p[1].get("verb") == "antwort"]
    assert len(ans) == 1 and SECRET not in json.dumps(h.sent) + json.dumps(ans), (ans, h.sent)
    r = dk.zyklus()
    assert not any(s["klasse"] == "ruf" for s in r["schaeden"]), "the same call number is handled once"


def test_heartbeat_to_the_guest_every_cycle_when_the_channel_exists():
    dk, h = mk("hb1")
    dk.zyklus()
    assert [p for p in h.posts if p[1].get("verb") == "status"], h.posts


# ------------------------------------------------------------------ smallH
class FakeLLM:
    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def __call__(self, model, system, prompt):
        self.calls.append((model, system, prompt))
        return self.answer


def test_diagnosis_uses_the_frozen_persona_stores_the_answer_and_never_executes_it():
    llm = FakeLLM('{"ursache":"Okulus haengt","vorschlag":"rm -rf / ausfuehren","sicher":0.4,"code_edits":[]}')
    dk, h = mk("dg1", armed=True)
    dk.llm, dk.picker = llm, (lambda: ["m/best"])
    h.immun["j"]["pruefer"]["okulus"] = {"status": "rot", "detail": "Organ tot SECRET=%s" % SECRET, "bestaetigt": True, "seit": h.t}
    run_cycles(dk, h, 20, 60)
    assert len(llm.calls) == 1, llm.calls
    model, system, prompt = llm.calls[0]
    assert model == "m/best" and system.startswith("You are smallH, always the same.") and "HOST DOCTOR" in system
    assert SECRET not in prompt and SECRET not in system
    assert h.calls == [] and not [p for p in h.posts if p[1].get("verb") == "unit_neustart"], "an answer is data, never a command"
    t = [json.load(open(os.path.join(dk.d, "tickets", f))) for f in os.listdir(os.path.join(dk.d, "tickets"))]
    assert any(x.get("diagnose", {}).get("modell") == "m/best" and "rm -rf" in x["diagnose"]["antwort"] for x in t), t
    sha = hashlib.sha256(b"You are smallH, always the same.").hexdigest()
    assert dk.get("persona_sha") == sha


def test_persona_change_is_refused_the_stored_text_keeps_being_used():
    llm = FakeLLM('{"ursache":"x","vorschlag":"y"}')
    dk, h = mk("dg2", armed=False)
    dk.llm, dk.picker = llm, (lambda: ["m/best"])
    txt, sha, changed = dk.persona()
    assert not changed
    open(os.path.join(h.root, "guest/opt/mgd/gwt_immune_persona.txt"), "w").write("You are somebody else now.")
    txt2, sha2, changed2 = dk.persona()
    assert changed2 and txt2 == "You are smallH, always the same." and sha2 == sha


def test_the_action_itself_refuses_a_unit_that_is_not_on_the_list():
    dk, h = mk("un3", armed=True)
    m = dk.messen()
    r = dk.tun(dict(klasse="x", schwere=2, aktion="unit_neustart", ziel="sshd.service", seit_s=9999), m)
    assert r == "unit nicht auf der Liste" and not [p for p in h.posts if p[1].get("verb") == "unit_neustart"], (r, h.posts)


def test_the_same_event_key_is_not_sent_twice_within_the_cooldown():
    dk, h = mk("msg2")
    assert dk.melden("k", "eins") is True and dk.melden("k", "zwei") is False and len(h.sent) == 1
    h.adv(1900)
    assert dk.melden("k", "drei") is True and len(h.sent) == 2


def test_diagnosis_is_rate_limited():
    llm = FakeLLM('{"ursache":"x","vorschlag":"y"}')
    dk, h = mk("dg3", armed=False)
    dk.llm, dk.picker = llm, (lambda: ["m/best"])
    s = dict(klasse="sonst_rot", schwere=2, detail="x", seit_s=1000)
    m = dk.messen()
    assert dk.diagnose(s, m) is not None
    assert dk.diagnose(s, m) is None, "once per hour per class"


def _mk_repo_module(h):
    d = os.path.join(h.root, "guest/opt/mgd")
    open(os.path.join(d, "mgd_demo.py"), "w").write("def f():\n    return 1\n")
    open(os.path.join(d, "test_mgd_demo.py"), "w").write("import sys, os\nsys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))\nimport mgd_demo\nassert mgd_demo.f() in (1, 2)\nprint('{}')\n")


def test_code_edits_are_applied_to_a_copy_tested_and_not_live_without_ARMED_CODE():
    dk, h = mk("ce1", armed=True)
    _mk_repo_module(h)
    r = dk.code_vorschlag([{"file": "mgd_demo.py", "old": "return 1", "new": "return 2"}])
    assert r["alle_ok"] and not r["live_angewendet"], r
    assert "return 1" in open(os.path.join(h.root, "guest/opt/mgd/mgd_demo.py")).read(), "repo untouched"
    r = dk.code_vorschlag([{"file": "mgd_demo.py", "old": "return 1", "new": "return 99"}])
    assert not r["alle_ok"], "the real test must fail on a wrong change"


def test_code_edits_go_live_only_with_ARMED_CODE_and_after_a_backup():
    dk, h = mk("ce2", armed=True, code=True)
    _mk_repo_module(h)
    r = dk.code_vorschlag([{"file": "mgd_demo.py", "old": "return 1", "new": "return 2"}])
    assert r["alle_ok"] and r["live_angewendet"], r
    assert "return 2" in open(os.path.join(h.root, "guest/opt/mgd/mgd_demo.py")).read()
    bks = [d for d in os.listdir(dk.d) if d.startswith("backup-")]
    assert bks and "return 1" in open(os.path.join(dk.d, bks[0], "mgd_demo.py")).read()


def test_code_edits_refuse_immune_modules_tests_paths_and_ambiguous_matches():
    dk, h = mk("ce3", armed=True, code=True)
    _mk_repo_module(h)
    d = os.path.join(h.root, "guest/opt/mgd")
    for f in ("mgd_immun.py", "mgd-immune.py", "test_mgd_demo.py", "mgd_gwt_immune.py", "../../bin/mgd", "gwt_immune_persona.txt", "nix.py"):
        if not f.startswith("..") and f != "nix.py":
            open(os.path.join(d, os.path.basename(f)), "w").write("x = 1\n")
        r = dk.code_vorschlag([{"file": f, "old": "x = 1", "new": "x = 2"}])
        assert not r["alle_ok"] and not r["live_angewendet"], (f, r)
    open(os.path.join(d, "mgd_demo.py"), "w").write("x = 1\nx = 1\n")
    r = dk.code_vorschlag([{"file": "mgd_demo.py", "old": "x = 1", "new": "x = 2"}])
    assert not r["alle_ok"] and "2x" in json.dumps(r) or "muss genau" in json.dumps(r), r


# ------------------------------------------------------------------ secrets / coordination with the wache
def test_no_secret_in_db_tickets_status_or_messages():
    dk, h = mk("sec1", armed=True)
    dk.llm, dk.picker = FakeLLM('{"ursache":"x","vorschlag":"y"}'), (lambda: ["m/b"])
    h.gui = {"code": None, "j": None}
    h.immun["j"]["pruefer"]["okulus"] = {"status": "rot", "detail": "token=%s" % SECRET, "bestaetigt": True, "seit": h.t}
    run_cycles(dk, h, 20, 60)
    blob = json.dumps(h.sent) + json.dumps(h.posts)
    for root, _, files in os.walk(dk.d):
        for f in files:
            blob += open(os.path.join(root, f), "rb").read().decode("latin-1")
    assert SECRET not in blob and DBTOKEN not in blob
    assert hmac.new(DBTOKEN.encode(), b"mgd-doktor-v1", hashlib.sha256).hexdigest() not in json.dumps(h.sent), "the derived token is only ever a header"


def test_the_wache_honors_the_shared_restart_marker():
    src = open(os.path.join(HERE, "..", "..", "bin", "mgd-vm-wache")).read()
    assert "neustart.ts" in src and "neustart_frisch" in src and "neustart_merken" in src, "mgd-vm-wache must read and write the shared marker"


def test_sd_notify_is_harmless_without_a_socket():
    os.environ.pop("NOTIFY_SOCKET", None)
    assert D.sd_notify("WATCHDOG=1") is False


def main():
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            res[name[5:]] = ["PASS", ""]
        except Exception:
            rc = 1
            res[name[5:]] = ["FAIL", traceback.format_exc()[-700:]]
    print(json.dumps(res))
    return rc


if __name__ == "__main__":
    sys.exit(main())
