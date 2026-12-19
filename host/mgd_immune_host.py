#!/usr/bin/env python3
"""Host immune entity for Machine God. Stdlib only."""
import http.server, json, os, py_compile, re, sqlite3, subprocess, sys, threading, time, urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

BOOTSTRAP_BOUNDS = {"fehler": 4, "artikel_suchtext": 8, "durable_memory": 7}
OWN_TABLES = {"pulse_meta", "pulse_epoch", "pulse_beat", "pulse_event", "pulse_beat_hour", "pulse_link", "dopamine_state", "f2_meinung", "grf_reading"}
ENTITY = "mg-immune"
OPEN = ("planned", "held", "needs_arm")
LADDER = ("smallh", "pool_code", "claude")

HERE = os.path.dirname(os.path.abspath(__file__))
MGD_BIN_DEFAULT = os.path.join(HERE, "..", "bin", "mgd")
REAL_IMAGES = ("data.img", "brain.img")

def _host_boot():
    try:
        return time.time() - float(open("/proc/uptime").read().split()[0])
    except (OSError, ValueError):
        return None


class Immune:
    def __init__(self, state_dir: str):
        self.state_dir = Path(state_dir).expanduser()
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.state_dir / "unified.db"
        self._init_db()
        self._tick_count: Dict[str, int] = {}

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS incidents (id INTEGER PRIMARY KEY AUTOINCREMENT, entity TEXT NOT NULL, worker TEXT NOT NULL, playbook TEXT NOT NULL, state TEXT NOT NULL, diagnosis TEXT, created_at REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS repair_attempts (id INTEGER PRIMARY KEY AUTOINCREMENT, entity TEXT NOT NULL, worker TEXT NOT NULL, playbook TEXT NOT NULL, action_kind TEXT NOT NULL, action_json TEXT NOT NULL, outcome TEXT NOT NULL, created_at REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS playbooks (id TEXT PRIMARY KEY, entity TEXT NOT NULL, worker TEXT NOT NULL, tries INTEGER NOT NULL DEFAULT 0, successes INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS body_state (id INTEGER PRIMARY KEY AUTOINCREMENT, entity TEXT NOT NULL, worker TEXT NOT NULL, signs_json TEXT NOT NULL, created_at REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS repair_requests (id INTEGER PRIMARY KEY AUTOINCREMENT, entity TEXT NOT NULL, worker TEXT NOT NULL, playbook TEXT, symptom TEXT NOT NULL, evidence TEXT, priority INTEGER NOT NULL, state TEXT NOT NULL, created_at REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS budget_ledger (id INTEGER PRIMARY KEY AUTOINCREMENT, entity TEXT NOT NULL, worker TEXT NOT NULL, kind TEXT NOT NULL, why TEXT, created_at REAL NOT NULL);
            """)
            for pb in ("vm_down", "host_reboot", "gui_unhealthy", "journal_dirty", "brain_polluted", "selftest_disk_full", "bridge_init", "unknown"):
                conn.execute("INSERT OR IGNORE INTO playbooks (id, entity, worker, tries, successes) VALUES (?, ?, ?, 0, 0)", (pb, ENTITY, "host"))

    def _mode(self) -> str:
        if (self.state_dir / "AUS").exists(): return "off"
        if (self.state_dir / "HOLD").exists(): return "hold"
        if (self.state_dir / "ARMED").exists(): return "armed"
        return "shadow"

    def _armed_only(self):
        """ARMED per playbook: ids listed in ARMED_ONLY act, everything else only plans; no file = all armed"""
        try:
            return sorted({l.strip() for l in open(self.state_dir / "ARMED_ONLY") if l.strip()})
        except OSError:
            return None

    def _armed_for(self, pb_id: str) -> bool:
        only = self._armed_only()
        return self._mode() == "armed" and (only is None or pb_id in only)

    def _record_body_state(self, signs: Dict[str, Any], worker: str = "host"):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("INSERT INTO body_state (entity, worker, signs_json, created_at) VALUES (?, ?, ?, ?)", (ENTITY, worker, json.dumps(signs), time.time()))

    def _incident(self, playbook: str, state: str, diagnosis: Optional[str] = None, worker: str = "host") -> int:
        with sqlite3.connect(self.db_path) as conn:
            if state in OPEN and diagnosis is None:   # a lasting condition is one open incident, not one row per tick
                row = conn.execute("SELECT id FROM incidents WHERE playbook=? AND state=?", (playbook, state)).fetchone()
                if row: return row[0]
            return conn.execute("INSERT INTO incidents (entity, worker, playbook, state, diagnosis, created_at) VALUES (?, ?, ?, ?, ?, ?)", (ENTITY, worker, playbook, state, diagnosis, time.time())).lastrowid

    def _log_attempt(self, playbook: str, action: Dict[str, Any], outcome: str, worker: str = "host"):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("INSERT INTO repair_attempts (entity, worker, playbook, action_kind, action_json, outcome, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)", (ENTITY, worker, playbook, action.get("kind", ""), json.dumps(action), outcome, time.time()))

    def _update_playbook(self, playbook: str, success: bool):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("UPDATE playbooks SET tries = tries + 1, successes = successes + ? WHERE id = ?", (1 if success else 0, playbook))

    def _playbook_stats(self, playbook: str) -> tuple[int, int]:
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute("SELECT tries, successes FROM playbooks WHERE id = ?", (playbook,)).fetchone()
            return row if row else (0, 0)

    def _should_skip_playbook(self, playbook: str) -> bool:
        tries, successes = self._playbook_stats(playbook)
        return tries >= 3 and (successes / tries) < 0.3

    def _create_repair_request(self, playbook: str, worker: str = "host"):
        tries, successes = self._playbook_stats(playbook)
        with sqlite3.connect(self.db_path) as conn:
            if conn.execute("SELECT 1 FROM repair_requests WHERE playbook=? AND state='open'", (playbook,)).fetchone(): return
            conn.execute("INSERT INTO repair_requests (entity, worker, playbook, symptom, evidence, priority, state, created_at) VALUES (?, ?, ?, ?, ?, ?, 'open', ?)", (ENTITY, worker, playbook, f"playbook {playbook} failed repeatedly", f"tries={tries}, successes={successes}", 3, time.time()))

    def _reboot_acted(self, host_boot) -> bool:
        if not host_boot:
            return False
        with sqlite3.connect(self.db_path) as conn:
            return bool(conn.execute("SELECT 1 FROM incidents WHERE playbook='host_reboot' AND created_at >= ? AND state != 'planned'", (host_boot,)).fetchone())

    def _was_up_before_boot(self, host_boot) -> bool:
        """True when the last body_state before this host boot saw the VM running and host_reboot has not acted since the boot."""
        if not host_boot or self._reboot_acted(host_boot):
            return False
        with sqlite3.connect(self.db_path) as conn:
            for (sj,) in conn.execute("SELECT signs_json FROM body_state WHERE created_at >= ?", (host_boot,)):
                if '"vm_running": true' in sj:   # the VM already ran this boot: a later down is deliberate (patch window), never undo it
                    return False
            row = conn.execute("SELECT signs_json FROM body_state WHERE created_at < ? ORDER BY created_at DESC LIMIT 1", (host_boot,)).fetchone()
        try:
            return bool(row) and json.loads(row[0]).get("vm_running") is True
        except ValueError:
            return False

    def _match_playbooks(self, signs: Dict[str, Any]) -> List[Dict[str, Any]]:
        plays, vm_running, health, stopped_on_purpose = [], signs.get("vm_running", True), signs.get("health", True), signs.get("stopped_on_purpose", False)
        needs_recovery, brain_rows, selftest_error, bridge_failures, unknown_signs = signs.get("needs_recovery", []), signs.get("brain_rows", {}), signs.get("selftest_error", ""), signs.get("bridge_failures", 0), signs.get("unknown_signs", [])
        if not vm_running and not stopped_on_purpose:
            plays.append({"id": "vm_down", "actions": [{"kind": "fsck", "image": "data.img"}, {"kind": "fsck", "image": "brain.img"}, {"kind": "vm_up"}], "check": lambda s: s.get("vm_running") is True})
        if vm_running and health is False:
            self._tick_count["gui_unhealthy"] = self._tick_count.get("gui_unhealthy", 0) + 1
            if self._tick_count["gui_unhealthy"] >= 3:
                plays.append({"id": "gui_unhealthy", "actions": [{"kind": "vm_restart"}], "check": lambda s: s.get("health") is True})
        else:
            self._tick_count.pop("gui_unhealthy", None)
        reboot = not vm_running and stopped_on_purpose and self._was_up_before_boot(signs.get("host_boot"))
        if reboot:   # laptop rebooted under a running VM (Gabriel 2026-12-15): bring it back once per boot; this fscks both disks too
            plays.append({"id": "host_reboot", "actions": [{"kind": "fsck", "image": "data.img"}, {"kind": "fsck", "image": "brain.img"}, {"kind": "vm_up"}], "check": lambda s: s.get("vm_running") is True})
        if not vm_running and needs_recovery and stopped_on_purpose and not reboot and not self._reboot_acted(signs.get("host_boot")):   # on a crash vm_down already fscks both disks
            for img in needs_recovery:
                plays.append({"id": "journal_dirty", "actions": [{"kind": "fsck", "image": img}], "check": lambda s, i=img: i not in s.get("needs_recovery", [])})
        if any(brain_rows.get(k, 0) > BOOTSTRAP_BOUNDS.get(k, 0) * 10 for k in BOOTSTRAP_BOUNDS):
            plays.append({"id": "brain_polluted", "actions": [], "check": lambda s: not any(s.get("brain_rows", {}).get(k, 0) > BOOTSTRAP_BOUNDS.get(k, 0) * 10 for k in BOOTSTRAP_BOUNDS)})
        if "disk is full" in selftest_error.lower():
            plays.append({"id": "selftest_disk_full", "actions": [], "check": lambda s: "disk is full" not in s.get("selftest_error", "").lower()})
        if bridge_failures > 0:
            plays.append({"id": "bridge_init", "actions": [], "check": lambda s: s.get("bridge_failures", 0) == 0})
        for sign in unknown_signs:
            plays.append({"id": "unknown", "actions": [], "check": lambda s: True, "diagnosis_sign": sign})
        return plays

    def tick(self, env: Any):
        mode = self._mode()
        if mode == "off": return
        signs = env.probe()
        self._record_body_state(signs)
        for pb in self._match_playbooks(signs):
            pb_id = pb["id"]
            if self._should_skip_playbook(pb_id):
                self._create_repair_request(pb_id); continue
            if mode == "shadow" or (mode == "armed" and not self._armed_for(pb_id)):
                self._incident(pb_id, "planned")
                if pb_id == "unknown" and "diagnosis_sign" in pb:
                    self._incident(pb_id, "planned", diagnosis=env.ask(f"Diagnose: {pb['diagnosis_sign']}"))
                continue
            if mode == "hold":
                self._incident(pb_id, "held"); continue
            if pb_id == "brain_polluted":
                if not (self.state_dir / "ARMED_brain_rebuild").exists():
                    self._incident(pb_id, "needs_arm"); continue
                pb["actions"] = [{"kind": "brain_rebuild", "keep": list(OWN_TABLES), "backup": True}]
            if pb_id == "unknown" and "diagnosis_sign" in pb:
                self._incident(pb_id, "planned", diagnosis=env.ask(f"Diagnose: {pb['diagnosis_sign']}"))
                self._update_playbook(pb_id, True); continue
            if not pb["actions"]:   # incident-only sign (bridge_init, selftest_disk_full): nothing ran, so nothing to score; P3 escalates it
                self._incident(pb_id, "planned"); continue
            all_ok = True
            for action in pb["actions"]:
                ok = env.run(action)
                self._log_attempt(pb_id, action, "ok" if ok else "failed")
                if not ok: all_ok = False
            if all_ok:
                check_signs = env.probe()
                healthy = pb.get("check", lambda s: True)(check_signs)
                self._incident(pb_id, "fixed" if healthy else "failed")
                self._update_playbook(pb_id, healthy)
            else:
                self._incident(pb_id, "failed")
                self._update_playbook(pb_id, False)
            if self._should_skip_playbook(pb_id):
                self._create_repair_request(pb_id)

    def _claude_cap(self):
        try:
            return int(open(os.path.join(self.state_dir, "CLAUDE_CAP")).read().strip())
        except (OSError, ValueError):
            return None

    def budget_take(self, kind: str, why: str, worker: str = "host") -> bool:
        if kind != "claude": return True
        today_start = time.time() - (time.time() % 86400)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            cap = self._claude_cap()                # None = no cap (Gabriel 2026-12-15); Claude stays the last rung
            if cap is not None and conn.execute("SELECT count(*) FROM budget_ledger WHERE entity = ? AND kind = ? AND created_at >= ?", (ENTITY, kind, today_start)).fetchone()[0] >= cap:
                return False
            conn.execute("INSERT INTO budget_ledger (entity, worker, kind, why, created_at) VALUES (?, ?, ?, ?, ?)", (ENTITY, worker, kind, why, time.time()))
        return True

    def escalate(self, request_id: int, fixer) -> str:
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute("SELECT state FROM repair_requests WHERE id = ?", (request_id,)).fetchone()
        if not row:
            return "not_found"
        if row[0] == "closed":
            return "closed"

        mode = self._mode()
        if mode == "off":
            return "off"
        if mode == "hold":
            return "held"
        if mode == "shadow" or not self._armed_for("ladder"):
            self._incident(f"request:{request_id}", "planned")
            return "planned"

        with sqlite3.connect(self.db_path) as conn:
            req_row = conn.execute("SELECT entity, worker, playbook, symptom, evidence, priority FROM repair_requests WHERE id = ?", (request_id,)).fetchone()
        if not req_row:
            return "not_found"
        request_dict = {"id": request_id, "entity": req_row[0], "worker": req_row[1], "playbook": req_row[2], "symptom": req_row[3], "evidence": req_row[4], "priority": req_row[5]}

        playbook = f"request:{request_id}"
        for step in LADDER:
            if step == "claude" and not self.budget_take("claude", f"request {request_id}"):
                return "budget_exhausted"

            try:
                fix = fixer.attempt(step, request_dict)
            except Exception as exc:   # a crashing worker is a step without a fix, not the end of the ladder
                fix = None
                self._log_attempt(playbook, {"kind": "attempt", "error": str(exc)[:300]}, "error", worker=step)
            if fix is None:
                self._log_attempt(playbook, {"kind": "attempt"}, "no_fix", worker=step)
                continue

            if not fixer.gate(fix):
                self._log_attempt(playbook, {"kind": "gate"}, "gate_failed", worker=step)
                continue

            handle = None
            try:
                handle = fixer.deploy(fix)
                healthy = fixer.check(request_dict)
            except Exception as exc:
                healthy = False
                self._log_attempt(playbook, {"kind": "deploy", "error": str(exc)[:300]}, "error", worker=step)
            if healthy:
                self._log_attempt(playbook, {"kind": "deploy"}, "fixed", worker=step)
                self.close_request(request_id, f"fixed by {step}", worker=step)
                return "fixed"
            else:
                if handle is not None:
                    fixer.rollback(handle)
                self._log_attempt(playbook, {"kind": "rollback"}, "rolled_back", worker=step)
                self._incident(playbook, "rolled_back", worker=step)
                continue

        return "failed"

    def escalate_open(self, fixer, retry_after: int):
        now = time.time()
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute("""
                SELECT id FROM repair_requests
                WHERE state = 'open'
                ORDER BY priority, id
            """).fetchall()
        try:
            for (rid,) in rows:
                with sqlite3.connect(self.db_path) as conn:
                    incident = conn.execute("""
                        SELECT created_at FROM incidents
                        WHERE playbook = ? AND state IN ('rolled_back', 'failed', 'planned')
                        ORDER BY created_at DESC LIMIT 1
                    """, (f"request:{rid}",)).fetchone()
                if incident and incident[0] > now - retry_after:
                    continue
                result = self.escalate(rid, fixer)
                if result in ("failed", "budget_exhausted"):   # wait retry_after before the next ladder run
                    self._incident(f"request:{rid}", "failed")
        finally:
            cleanup = getattr(fixer, "cleanup", None)
            if callable(cleanup):
                cleanup()

    def report_fault(self, symptom: str, evidence: str, priority: int, worker: str = "frankenstein") -> int:
        with sqlite3.connect(self.db_path) as conn:
            return conn.execute("INSERT INTO repair_requests (entity, worker, symptom, evidence, priority, state, created_at) VALUES (?, ?, ?, ?, ?, 'open', ?)", (ENTITY, worker, symptom, evidence, priority, time.time())).lastrowid

    def guest_event(self, worker: str = "guest", playbook: str = "", outcome: Optional[str] = None, detail: Optional[str] = None) -> bool:
        state = outcome or "logged"
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("INSERT INTO incidents (entity, worker, playbook, state, diagnosis, created_at) VALUES (?, ?, ?, ?, ?, ?)", (ENTITY, worker, playbook, state, detail, time.time()))
            if outcome:
                conn.execute("INSERT OR IGNORE INTO playbooks (id, entity, worker, tries, successes) VALUES (?, ?, ?, 0, 0)", (playbook, ENTITY, worker))
                conn.execute("UPDATE playbooks SET tries = tries + 1, successes = successes + ? WHERE id = ?", (1 if outcome == "fixed" else 0, playbook))
        return True

    def close_request(self, id: int, result: str, worker: str = "host") -> bool:
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute("UPDATE repair_requests SET state = 'closed' WHERE id = ?", (id,))
            if cur.rowcount == 0:
                return False
            conn.execute("INSERT INTO incidents (entity, worker, playbook, state, diagnosis, created_at) VALUES (?, ?, ?, 'fixed', ?, ?)", (ENTITY, worker, "request:%d" % id, result, time.time()))
        return True

    def status(self) -> Dict[str, Any]:
        mode = self._mode()
        with sqlite3.connect(self.db_path) as conn:
            incidents_open = conn.execute("SELECT count(*) FROM incidents WHERE entity = ? AND state IN ('planned', 'held', 'needs_arm')", (ENTITY,)).fetchone()[0]
            playbooks = {row[0]: {"tries": row[1], "successes": row[2]} for row in conn.execute("SELECT id, tries, successes FROM playbooks WHERE entity = ?", (ENTITY,))}
        return {"mode": mode, "armed_only": self._armed_only(), "incidents_open": incidents_open, "playbooks": playbooks}

class RealEnv:
    def __init__(self, mgd_home, gui_url='http://127.0.0.1:8861', dry=False, mgd_bin=None):
        self.mgd_home = mgd_home
        self.gui_url = gui_url
        self.dry = dry
        self.mgd_bin = mgd_bin or MGD_BIN_DEFAULT
        self.planned: List[List[str]] = []

    def _vm_alive(self):
        try:
            return os.path.exists("/proc/%d" % int(open(os.path.join(self.mgd_home, "eos", "run", "qemu.pid")).read().strip()))
        except (ValueError, OSError):
            return False

    def _url(self, path):
        return self.gui_url + path

    def _get_json(self, path):
        try:
            with urllib.request.urlopen(self._url(path), timeout=3) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception:
            return None

    def probe(self):
        pid_path = os.path.join(self.mgd_home, "eos", "run", "qemu.pid")
        pid = None
        if os.path.exists(pid_path):
            try:
                pid = int(open(pid_path).read().strip())
            except (ValueError, OSError):
                pid = None
        vm_running = self._vm_alive()
        stopped_on_purpose = not os.path.exists(pid_path)
        health = False
        try:
            with urllib.request.urlopen(self._url("/health"), timeout=3) as r:
                health = r.status == 200
        except Exception:
            health = False
        needs_recovery = []
        for img in () if vm_running else REAL_IMAGES:   # a mounted disk always shows needs_recovery
            try:
                out = subprocess.run(["dumpe2fs", "-h", os.path.join(self.mgd_home, img)], capture_output=True, text=True, timeout=30)
                if "needs_recovery" in (out.stdout + out.stderr):
                    needs_recovery.append(img)
            except Exception:
                pass
        data = self._get_json("/api/brain")
        brain_rows = data.get("rows", {}) if isinstance(data, dict) else {}
        return {
            "vm_running": vm_running,
            "stopped_on_purpose": stopped_on_purpose,
            "health": health,
            "needs_recovery": needs_recovery,
            "brain_rows": brain_rows,
            "selftest_error": "",
            "bridge_failures": 0,
            "host_boot": _host_boot(),
        }

    def run(self, action):
        kind = action.get("kind") if isinstance(action, dict) else None
        if kind == "fsck":
            image = action.get("image") if isinstance(action, dict) else None
            if image not in REAL_IMAGES or self._vm_alive():   # never fsck a mounted disk: the running guest owns it
                return False
            cmds = [["e2fsck", "-fy", os.path.join(self.mgd_home, image)]]
        elif kind == "vm_up":
            cmds = [[self.mgd_bin, "up"]]
        elif kind == "vm_restart":
            cmds = [[self.mgd_bin, "down"], [self.mgd_bin, "up"]]
        else:
            return False
        self.planned.extend(cmds)
        if self.dry:
            return True
        ok = True
        for cmd in cmds:
            try:
                rc = subprocess.run(cmd, timeout=300).returncode
            except Exception:
                rc = 1
            if kind == "fsck":
                ok = ok and rc in (0, 1)
            else:
                ok = ok and rc == 0
        return ok


class RealFixer:
    def __init__(self, repo: str, state_dir: str, dry: bool = False, ask=None, mgd_bin: Optional[str] = None):
        self.repo = repo
        self.state_dir = Path(state_dir).expanduser()
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.dry = dry
        self.ask = ask
        self.mgd_bin = mgd_bin or os.path.join(repo, "bin", "mgd")
        self.planned: List[List[str]] = []
        self.last_diagnosis = ""
        self._worktrees: List[str] = []

    def _post_omnipool(self, prompt: str) -> str:
        url = "http://127.0.0.1:8799/v1/chat/completions"
        data = json.dumps({"model": "omnipool-smallh", "messages": [{"role": "user", "content": prompt}]}).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", "X-Omnipool": "1"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                resp = json.loads(r.read().decode("utf-8"))
                return resp.get("choices", [{}])[0].get("message", {}).get("content", "") or ""
        except Exception:
            return ""

    def attempt(self, step: str, request: Dict[str, Any]):
        req_id = request.get("id", 0)
        symptom = request.get("symptom", "")
        evidence = request.get("evidence", "")

        if step == "smallh":
            prompt = f"Symptom: {symptom}\nEvidence: {evidence}\nDiagnose the root cause concisely."
            self.last_diagnosis = (self.ask or self._post_omnipool)(prompt)
            return None

        if step not in ("pool_code", "claude"):
            return None

        import time as _time
        ts = int(_time.time() * 1000)
        wt_name = f"req{req_id}-{step}-{ts}"
        wt_path = str(self.state_dir / "work" / wt_name)
        Path(wt_path).parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "-C", self.repo, "worktree", "add", "--detach", wt_path, "HEAD"], check=True, capture_output=True)
        self._worktrees.append(wt_path)

        diagnosis_part = f"\nPrevious diagnosis: {self.last_diagnosis}" if self.last_diagnosis else ""
        task = (
            f"Fix the root cause with the smallest change.\n"
            f"Symptom: {symptom}\nEvidence: {evidence}{diagnosis_part}\n"
            f"Add or update a test_<module>.py next to any changed guest/opt/mgd module.\n"
            f"Never touch secrets/hooks/vault. Do not commit."
        )

        if step == "pool_code":
            cmd = ["frank-agent", "-C", wt_path, task]
        else:
            cmd = ["claude", "-p", task, "--permission-mode", "acceptEdits"]

        try:
            subprocess.run(cmd, cwd=wt_path, timeout=1500, capture_output=True, text=True)
        except Exception:
            pass

        status_out = subprocess.run(["git", "-C", wt_path, "status", "--porcelain"], capture_output=True, text=True).stdout
        if not status_out.strip():
            return None

        changed, untracked = [], []
        for line in status_out.splitlines():
            if len(line) > 3:                       # porcelain: "XY path"
                changed.append(line[3:])
                if line[:2] == "??":
                    untracked.append(line[3:])

        diff_out = subprocess.run(["git", "-C", wt_path, "diff"], capture_output=True, text=True).stdout
        for f in untracked:
            try:
                content = open(os.path.join(wt_path, f)).read()
                diff_out += f"\n--- /dev/null\n+++ b/{f}\n@@ -0,0 +1,{len(content.splitlines())} @@\n"
                for cl in content.splitlines():
                    diff_out += f"+{cl}\n"
            except Exception:
                pass

        return {"step": step, "wt": wt_path, "files": sorted(changed), "diff": diff_out}

    def gate(self, fix: Optional[Dict[str, Any]]) -> bool:
        if not fix:
            return False
        wt = fix.get("wt")
        files = fix.get("files", [])
        for f in files:
            if f.endswith(".py"):
                try:
                    py_compile.compile(os.path.join(wt, f), doraise=True)
                except Exception:
                    return False
        guest_files = [f for f in files if f.startswith("guest/opt/mgd/") and f.endswith(".py") and not f.startswith("guest/opt/mgd/test_")]
        for f in guest_files:
            mod_name = os.path.basename(f)[:-3]
            test_file = f"test_{mod_name}.py"
            test_path = os.path.join(wt, "guest/opt/mgd", test_file)
            if not os.path.exists(test_path):
                return False
            try:
                rc = subprocess.run(["python3", test_file], cwd=os.path.join(wt, "guest/opt/mgd"), timeout=300).returncode
                if rc != 0:
                    return False
            except Exception:
                return False
        return True

    def deploy(self, fix: Dict[str, Any]) -> Dict[str, str]:
        if not (self.state_dir / "ARMED_deploy").exists():
            raise RuntimeError("deploy needs ARMED_deploy")

        wt = fix.get("wt")
        files = fix.get("files", [])
        guest_files = [f for f in files if f.startswith("guest/")]

        patch_args = ["%s:/%s" % (os.path.join(wt, f), f[len("guest/"):]) for f in guest_files]
        cmds = [[self.mgd_bin, "down"], ["python3", os.path.join(self.repo, "image", "patch_image.py")] + patch_args, [self.mgd_bin, "up"]]
        self.planned.extend(cmds)
        if self.dry:
            return {"rollback": "dry"}

        rollback_path = ""
        for cmd in cmds:                            # only this deploy's commands; stop on the first failure
            out = subprocess.run(cmd, timeout=600, capture_output=True, text=True)
            m = re.search(r"rollback: (\S+)", out.stdout)
            if m:
                rollback_path = m.group(1)
            if out.returncode != 0:
                if rollback_path:                   # image already patched: undo before reporting
                    self.rollback({"rollback": rollback_path})
                raise RuntimeError("deploy step failed rc=%d: %s" % (out.returncode, " ".join(cmd[:2])))
        if not rollback_path:
            raise RuntimeError("patch_image reported no rollback path")
        return {"rollback": rollback_path}

    def rollback(self, handle: Dict[str, str]):
        rb = handle.get("rollback", "")
        if self.dry or rb == "dry":
            return
        if not rb or not os.path.isfile(rb):
            raise RuntimeError("no rollback script: %r" % rb)
        cmds = [[self.mgd_bin, "down"], ["bash", rb], [self.mgd_bin, "up"]]
        self.planned.extend(cmds)
        for cmd in cmds:
            subprocess.run(cmd, timeout=600)

    def check(self, request: Dict[str, Any]) -> bool:
        try:
            with urllib.request.urlopen("http://127.0.0.1:8861/health", timeout=5) as r:
                return r.status == 200
        except Exception:
            return False

    def cleanup(self):
        for wt in self._worktrees:
            try:
                subprocess.run(["git", "-C", self.repo, "worktree", "remove", "--force", wt], capture_output=True)
            except Exception:
                pass
        try:
            subprocess.run(["git", "-C", self.repo, "worktree", "prune"], capture_output=True)
        except Exception:
            pass
        self._worktrees.clear()


_MAX_BODY = 65536

class _ImmuneHandler(http.server.BaseHTTPRequestHandler):
    immune = None  # set by make_server

    def log_message(self, *args):
        pass  # no request logging to stderr

    def _send_json(self, code, obj):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        if n > _MAX_BODY:
            self._send_json(413, {"error": "request entity too large"})
            return None  # body not read
        return self.rfile.read(n) if n else b""

    def _post_json(self):
        raw = self._read_body()
        if raw is None:
            return None
        try:
            return json.loads(raw.decode("utf-8")) if raw else {}
        except (ValueError, UnicodeDecodeError):
            self._send_json(400, {"error": "invalid json"})
            return None

    def do_GET(self):
        if self.path == "/status":
            self._send_json(200, self.immune.status())
        else:
            self._send_json(404, {"error": "not found"})

    def do_POST(self):
        if self.path == "/report_fault":
            body = self._post_json()
            if body is None:
                return
            symptom = body.get("symptom")
            if not symptom:
                self._send_json(400, {"error": "symptom required"})
                return
            try:
                priority = int(body.get("priority", 3))
            except (TypeError, ValueError):
                priority = 3
            rid = self.immune.report_fault(symptom, body.get("evidence", ""), priority, body.get("worker", "frankenstein"))
            self._send_json(200, {"id": rid})
        elif self.path == "/event":
            body = self._post_json()
            if body is None:
                return
            playbook = body.get("playbook")
            if not playbook:
                self._send_json(400, {"error": "playbook required"})
                return
            self.immune.guest_event(body.get("worker", "guest"), playbook, body.get("outcome"), body.get("detail"))
            self._send_json(200, {"ok": True})
        elif self.path == "/close":
            body = self._post_json()
            if body is None:
                return
            rid = body.get("id")
            if rid is None:
                self._send_json(400, {"error": "id required"})
                return
            if not self.immune.close_request(int(rid), body.get("result", ""), body.get("worker", "host")):
                self._send_json(404, {"error": "not found"})
                return
            self._send_json(200, {"ok": True})
        else:
            self._send_json(404, {"error": "not found"})

def make_server(immune, host='127.0.0.1', port=8869):
    class Handler(_ImmuneHandler):
        pass
    Handler.immune = immune
    return http.server.ThreadingHTTPServer((host, port), Handler)

def loop(immune, env, ticks=None, interval=60, fixer=None, retry_after=6*3600):
    while True:
        try:
            immune.tick(env)
        except Exception as exc:
            print(exc)
        if fixer is not None:
            try:
                immune.escalate_open(fixer, retry_after)
            except Exception as exc:
                print(exc)
        if ticks is not None:
            ticks -= 1
            if ticks <= 0:
                break
        time.sleep(interval)


def main():
    state_dir = os.environ.get("MGD_IMMUNE_HOST_DIR", str(Path.home() / "mgd" / "immune"))
    if len(sys.argv) > 1 and sys.argv[1] == "run":
        env = RealEnv(os.environ.get("MGD_HOME", os.path.expanduser("~/mgd")))
        im = Immune(state_dir)
        try:
            srv = make_server(im, "127.0.0.1", 8869)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
        except OSError as exc:
            print(exc)
        fixer = RealFixer(repo=os.environ.get('MGD_IMMUNE_REPO', str(Path(__file__).resolve().parent.parent)), state_dir=state_dir)
        loop(im, env, fixer=fixer)
        return
    print(json.dumps(Immune(state_dir).status()))

if __name__ == "__main__":
    main()