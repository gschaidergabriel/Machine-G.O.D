#!/usr/bin/env python3
"""mgd_cutover_dropins: switch systemd USER units and the Claude settings.json env to the DB bridge, and back. Part of the DB cutover (docs/umzug/db-cutover-vergleich.md).

  units-plan    --units U1 U2 ... --out DIR [--unitdir D]     write DIR/<unit>.service.d/mgd-db.conf for each unit (nothing installed); prints one line per unit
  units-install --src DIR --dest ~/.config/systemd/user       copy those drop-ins into place (only <unit>.service.d/mgd-db.conf, never overwrites other files)
  units-remove  --units U1 ... --dest ~/.config/systemd/user  remove exactly <unit>.service.d/mgd-db.conf (and the .d dir when empty)
  gate-install  --units U1 ... --flag FILE --dest D           drop-in `ConditionPathExists=!FLAG` for host-DB maintenance units (stay stopped while the flag file exists, also after reboot)
  settings-add  --file settings.json                          add PATH prefix + MGD_DB_* to the "env" block (backup first, atomic write, only these keys)
  settings-remove --file settings.json                        remove exactly those keys again (restores the previous PATH)

Unit drop-in = Environment (bridge URL, token FILE path, spool, mirror) + ExecStart rewritten with the interpreter replaced by sync/pyshim/python3
(venv interpreter kept via MGD_PY_REAL). The unit is taken from `systemctl --user cat`; units whose ExecStart is not python are reported SKIP (no change).
No secrets: only the token FILE PATH is written."""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SHIM = os.path.join(HERE, "pyshim", "python3")
HOME = os.path.expanduser("~")
DROP = "mgd-db.conf"
URL = "http://127.0.0.1:8871"
KEYS = ("MGD_DB_BRIDGE_URL", "MGD_DB_BRIDGE_TOKEN_FILE", "MGD_DB_SPOOL_DIR", "MGD_DB_MIRROR")


def bridge_env(mirror, home=HOME):
    return {"MGD_DB_BRIDGE_URL": URL, "MGD_DB_BRIDGE_TOKEN_FILE": home + "/mgd/secret/db.token", "MGD_DB_SPOOL_DIR": home + "/.local/state/mgd-dbspool", "MGD_DB_MIRROR": mirror}


def unit_text(unit, unitdir=None):
    if unitdir:   # tests / sandbox: read <unitdir>/<unit>.service (+ .d/*.conf) instead of asking systemd
        base = os.path.join(unitdir, unit + ".service")
        parts = [open(base).read()] if os.path.exists(base) else []
        d = base + ".d"
        if os.path.isdir(d):
            parts += [open(os.path.join(d, f)).read() for f in sorted(os.listdir(d)) if f.endswith(".conf") and f != DROP]
        return "\n".join(parts)
    r = subprocess.run(["systemctl", "--user", "cat", unit + ".service"], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else ""


def last_execstart(text):
    cur = None
    for ln in text.splitlines():
        m = re.match(r"\s*ExecStart=(.*)$", ln)
        if m:
            cur = None if not m.group(1).strip() else m.group(1).strip()   # an empty ExecStart= resets
    return cur


def rewrite_execstart(line):
    """Return (new_line, real_interpreter_or_None) or (None, reason). Only a leading python interpreter is replaced."""
    m = re.match(r"^([-@!:+]*)(\S+)(\s.*)?$", line)
    if not m:
        return None, "unparsable"
    prefix, exe, rest = m.group(1), m.group(2), m.group(3) or ""
    exe_x = exe.replace("%h", HOME)
    if os.path.abspath(exe_x) == SHIM:
        return None, "already bridged"
    if not re.search(r"(^|/)python3?(\.\d+)?$", exe_x):
        return None, "not a python ExecStart: " + os.path.basename(exe_x)
    real = None if exe_x in ("/usr/bin/python3", "python3") else exe
    return "%s%s%s" % (prefix, SHIM, rest), real


def plan_unit(unit, out, mirror, unitdir=None, home=HOME):
    text = unit_text(unit, unitdir)
    if not text:
        return "SKIP %s: unit not found" % unit
    es = last_execstart(text)
    if not es:
        return "SKIP %s: no ExecStart" % unit
    new, real = rewrite_execstart(es)
    if new is None:
        return "SKIP %s: %s" % (unit, real)
    env = bridge_env(mirror, home)
    if real:
        env["MGD_PY_REAL"] = real
    lines = ["# mgd DB cutover: unit talks to the VM DB over the bridge. Remove this file (+ daemon-reload, restart) to go back. No secrets: token FILE path only.", "[Service]"]
    lines += ['Environment="%s=%s"' % (k, v) for k, v in env.items()]
    lines += ["ExecStart=", "ExecStart=" + new]
    d = os.path.join(out, unit + ".service.d")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, DROP), "w") as f:
        f.write("\n".join(lines) + "\n")
    return "PLAN %s%s" % (unit, " (venv interpreter via MGD_PY_REAL)" if real else "")


def units_install(src, dest):
    n = 0
    for d in sorted(os.listdir(src)):
        s = os.path.join(src, d, DROP)
        if d.endswith(".service.d") and os.path.isfile(s):
            t = os.path.join(dest, d)
            os.makedirs(t, exist_ok=True)
            shutil.copy2(s, os.path.join(t, DROP))
            n += 1
    return n


def units_remove(units, dest, name=DROP):
    n = 0
    for u in units:
        d = os.path.join(dest, u + ".service.d")
        f = os.path.join(d, name)
        if os.path.isfile(f):
            os.remove(f)
            n += 1
            if not os.listdir(d):
                os.rmdir(d)
    return n


def gate_install(units, flag, dest):
    for u in units:
        d = os.path.join(dest, u + ".service.d")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "mgd-db-gate.conf"), "w") as f:
            f.write("# mgd DB cutover: the host DB is frozen, this host-DB maintenance unit must not run (it could 'repair' the frozen file). Rueckweg removes the flag + this file.\n"
                    "[Unit]\nConditionPathExists=!%s\n" % flag)
    return len(units)


def _atomic_json(path, data, orig_mode):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".settings.")
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.chmod(tmp, orig_mode)
    os.replace(tmp, path)


def settings_add(path, mirror, home=HOME):
    st = os.stat(path)
    bak = "%s.bak-vor-dbumzug-%s" % (path, time.strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(path, bak)
    data = json.load(open(path))
    env = data.setdefault("env", {})
    shimdir = os.path.dirname(SHIM)
    if "PATH" not in env:
        env["MGD_DB_PATH_WAS_UNSET"] = "1"
    cur = env.get("PATH") or os.environ.get("PATH", "")
    if shimdir not in cur.split(":"):
        env["PATH"] = shimdir + ":" + cur
    for k, v in bridge_env(mirror, home).items():
        env[k] = v
    _atomic_json(path, data, st.st_mode & 0o777)
    return bak


def settings_remove(path):
    st = os.stat(path)
    data = json.load(open(path))
    env = data.get("env", {})
    shimdir = os.path.dirname(SHIM)
    if "PATH" in env:
        parts = [p for p in env["PATH"].split(":") if p != shimdir]
        if env.get("MGD_DB_PATH_WAS_UNSET") == "1" or not parts:
            env.pop("PATH", None)
        else:
            env["PATH"] = ":".join(parts)
    env.pop("MGD_DB_PATH_PREV", None)
    env.pop("MGD_DB_PATH_WAS_UNSET", None)
    for k in KEYS:
        env.pop(k, None)
    _atomic_json(path, data, st.st_mode & 0o777)


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = a.add_subparsers(dest="cmd", required=True)
    for name in ("units-plan", "units-install", "units-remove", "gate-install", "settings-add", "settings-remove"):
        p = sub.add_parser(name)
        p.add_argument("--units", nargs="*", default=[])
        p.add_argument("--out")
        p.add_argument("--src")
        p.add_argument("--dest", default=os.path.join(HOME, ".config/systemd/user"))
        p.add_argument("--unitdir")
        p.add_argument("--file")
        p.add_argument("--flag")
        p.add_argument("--name", default=DROP)
        p.add_argument("--mirror", default="/var/lib/entityos/data/unified.db")
    o = a.parse_args(argv)
    if o.cmd == "units-plan":
        os.makedirs(o.out, exist_ok=True)
        for u in o.units:
            print(plan_unit(u, o.out, o.mirror, o.unitdir))
    elif o.cmd == "units-install":
        print("installed %d drop-ins" % units_install(o.src, o.dest))
    elif o.cmd == "units-remove":
        print("removed %d drop-ins" % units_remove(o.units, o.dest, o.name))
    elif o.cmd == "gate-install":
        print("gated %d units" % gate_install(o.units, o.flag, o.dest))
    elif o.cmd == "settings-add":
        print("settings.json updated, backup: " + settings_add(o.file, o.mirror))
    elif o.cmd == "settings-remove":
        settings_remove(o.file)
        print("settings.json env restored")
    return 0


if __name__ == "__main__":
    sys.exit(main())
