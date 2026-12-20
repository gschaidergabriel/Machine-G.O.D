#!/usr/bin/env python3
"""mgd-sync: port the host Claude Code configuration into the guest data disk (layer 1), without local-model hooks and without secrets.
  mgd_sync.py          build $MGD_HOME/stage/home-mg + LOCAL_MODEL_EXCLUDED.md + $MGD_HOME/data.img, print SYNC_DONE
  mgd_sync.py --audit  re-detect local-model use on the staged config, print 'violations: N', rc 0 only if N == 0"""
import json
import os
import time
import re
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import localmodel as lm  # noqa: E402

MGD_HOME = os.environ.get("MGD_HOME") or os.path.expanduser("~/mgd")
SRC = os.environ.get("MGD_SRC_HOME") or os.path.expanduser("~")
STAGE = os.path.join(MGD_HOME, "stage")
GUEST = os.path.join(STAGE, "home-mg")
HOST_HOME = os.environ.get("MGD_HOST_HOME") or os.path.expanduser("~")
GUEST_HOME = "/home/mg"

def _project_dir_name(path):
    """Claude's project-dir naming rule: cwd with / and . replaced by -"""
    return "-" + path.lstrip("/").replace("/", "-").replace(".", "-")

_default_memory_project = "-home-immortal369-repos-github-all-agentzero-2026-08-22-prototype"
_memory_project = os.environ.get("MGD_MEMORY_SRC")
if _memory_project:
    pass
elif HOST_HOME == "/home/immortal369":
    _memory_project = _default_memory_project
else:
    _memory_project = _project_dir_name(HOST_HOME)
MEMORY_SRC = os.path.join(SRC, ".claude/projects", _memory_project, "memory")
SKIP_DIRS = {"rl2", "emb", "run", "__pycache__", ".git", "node_modules", "backups"}
SKIP_FILE = re.compile(r"(?i)\.(db|sqlite3?|npz|npy|gguf|log|pyc)$|\.db-|\.bak|\.backup")
SECRET_NAME = re.compile(r"(?i)keys?\.env|\.key$|\.pem$|cookie|token|secret|credential|id_rsa|id_ed25519|vault|last-resort|\.ssh|\.netrc|\.gnupg|auth\.json")
SECRET_TEXT = {"github-oauth": r"gho_[A-Za-z0-9]{20}", "github-pat": r"ghp_[A-Za-z0-9]{20}", "sk-key": r"sk-[A-Za-z0-9]{30}",
               "nvapi": r"nvapi-[A-Za-z0-9_-]{20}", "google-api": r"AIza[0-9A-Za-z_-]{30}", "slack": r"xox[bap]-[A-Za-z0-9-]{20}",
               "private-key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----"}
SECRET_RE = {k: re.compile(v) for k, v in SECRET_TEXT.items()}
DROP_SETTINGS = ("statusLine", "enabledPlugins", "extraKnownMarketplaces", "voice", "voiceEnabled", "sandbox", "model")
DROP_ENV = ("CLAUDE_CODE_PLUGIN_DIRS", "CLAUDE_CODE_SUBAGENT_MODEL", "ANTHROPIC_DEFAULT_SONNET_MODEL",
            "ANTHROPIC_DEFAULT_OPUS_MODEL", "ANTHROPIC_DEFAULT_HAIKU_MODEL",
            # the guest reaches the omnipool through its own relay (127.0.0.1:8799, set by mgd-gui); a host value points at a port the guest does not have
            "ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_API_KEY", "ANTHROPIC_MODEL")
stats = {"files": 0, "bytes": 0, "secrets_dropped": 0}
dropped = []


def say(msg):
    print(msg, flush=True)


def is_text(raw):
    return b"\0" not in raw[:8192]


def copy_file(src, dst):
    """copy with path rewrite; drop files that contain secret-like text. returns True if copied"""
    if os.path.islink(src) or not os.path.isfile(src) or SECRET_NAME.search(os.path.basename(src)):
        return False
    if os.path.getsize(src) > 3 << 20 or SKIP_FILE.search(os.path.basename(src)):
        return False
    raw = open(src, "rb").read()
    if is_text(raw):
        text = raw.decode("utf-8", "replace")
        for name, rx in SECRET_RE.items():
            if rx.search(text):
                dropped.append("- %s: pattern %s" % (src.replace(SRC, "~"), name))
                stats["secrets_dropped"] += 1
                return False
        raw = text.replace(HOST_HOME, GUEST_HOME).encode("utf-8")
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(dst, "wb") as f:
        f.write(raw)
    os.chmod(dst, os.stat(src).st_mode & 0o777)
    stats["files"] += 1
    stats["bytes"] += len(raw)
    return True


def copy_tree(src, dst, skip_dirs=SKIP_DIRS):
    if not os.path.isdir(src):
        return
    for dp, dns, fns in os.walk(src):
        dns[:] = [d for d in dns if d not in skip_dirs and not d.startswith("backup") and ".bak" not in d
                  and not os.path.islink(os.path.join(dp, d)) and not SECRET_NAME.search(d)]
        for fn in fns:
            copy_file(os.path.join(dp, fn), os.path.join(dst, os.path.relpath(os.path.join(dp, fn), src)))


ROOTFS = os.environ.get("MGD_ROOTFS_TREE", os.path.expanduser("~/mgd/rootfs-tree"))


def interp_missing(cmd):
    """First real program of a hook command (skipping env/flags/VAR=x); returns it if the guest rootfs has no such binary, else None.
    Shell builtins and a missing rootfs tree never count as missing (fails open)."""
    import shlex
    if not os.path.isdir(ROOTFS):
        return None
    try:
        t = shlex.split(cmd)
    except ValueError:
        return None
    i = 0
    while i < len(t) and (t[i] == "env" or t[i].startswith("-") or "=" in t[i] or (i > 0 and t[i - 1] == "-u")):
        i += 1
    if i >= len(t) or t[i] in ("cd", "exec", "test", "[", ":", "true", "export", "source", "."):
        return None
    ex = t[i]
    if ex.startswith("/"):
        return None if os.path.exists(ROOTFS + ex) else ex
    for d in ("usr/local/bin", "usr/bin", "bin", "usr/sbin", "sbin"):
        if os.path.exists(os.path.join(ROOTFS, d, ex)):
            return None
    return ex


def filter_settings():
    try:   # a fresh public install has no host Claude settings: the guest then starts with none
        s = json.load(open(os.path.join(SRC, ".claude/settings.json")))
    except FileNotFoundError:
        s = {}
    s = json.loads(json.dumps(s).replace(HOST_HOME, GUEST_HOME))
    for k in DROP_SETTINGS:
        s.pop(k, None)
    for k in DROP_ENV:
        (s.get("env") or {}).pop(k, None)
    local_lines, not_ported, kept = [], [], 0
    hooks = s.get("hooks") or {}
    for ev in list(hooks):
        groups = []
        for g in hooks[ev]:
            keep = []
            for h in g.get("hooks", []):
                cmd = h.get("command", "")
                short = cmd.replace("\n", " ")[:120]
                _, missing = lm.resolve_tokens(cmd, GUEST)
                hits = lm.closure_hits(cmd, GUEST, roots=(os.path.join(GUEST, ".claude/star"),))
                if missing:
                    not_ported.append("- %s: %s :: script not in ported tree (%s)" % (ev, short, missing[0].replace(GUEST, "~")))
                elif interp_missing(cmd):
                    not_ported.append("- %s: %s :: program not in guest image (%s)" % (ev, short, interp_missing(cmd)))
                elif hits:
                    local_lines.append("- %s: %s :: %s in %s" % (ev, short, hits[0][1], hits[0][0].replace(GUEST, "~")))
                else:
                    keep.append(h)
                    kept += 1
            if keep:
                groups.append(dict(g, hooks=keep))
        if groups:
            hooks[ev] = groups
        else:
            del hooks[ev]
    # EINS-WERDEN: the host chatgpt_tor hook points at host-only tools (`chatgpt status`, work gate); use the VM edition (Omnipool first)
    for _ev, _gs in hooks.items():
        for _g in _gs:
            for _h in _g.get("hooks", []):
                _h["command"] = _h.get("command", "").replace("/home/mg/.claude/hooks/chatgpt_tor.py", "/opt/mgd/hooks/chatgpt_tor_vm.py")
    hooks = s.setdefault("hooks", hooks)
    for ev, arg in (("UserPromptSubmit", "prompt"), ("Stop", "stop")):  # Machine God GWT: one competition per turn (shadow by default), fails open
        hooks.setdefault(ev, []).append({"hooks": [{"type": "command", "command": "python3 /opt/mgd/mgd_gwt_hook.py " + arg, "timeout": 60 if arg == "prompt" else 10}]})
    try:   # Welle owner step: register the 22 ported hooks (/opt/mgd/hooks) in the same pass, so the data image built at the end of sync() already carries them (idempotent; same as sync/mgd-hooks-apply)
        import mgd_hooks_settings as HS
        s, _added = HS.merge(s, json.load(open(HS.OVERLAY)))
    except (ImportError, OSError, ValueError) as e:
        say("WARN hooks overlay not merged: %s" % e)
    # Machine God claim guard: blocks "done/saved" claims about a file that does not exist (kill switch ~/.mgd/claimguard.off, fails open)
    # Machine God claim guard: blocks "done/saved" claims about a file that does not exist (kill switch ~/.mgd/claimguard.off, fails open)
    hooks.setdefault("Stop", []).append({"hooks": [{"type": "command", "command": "python3 /opt/mgd/mgd_claimguard.py", "timeout": 10}]})
    return s, kept, local_lines, not_ported


def write_reports(local_lines, not_ported, skill_flags):
    head = ["# Local-model items excluded from the guest (static detector, approximate)", "# patterns: " + lm.PATTERN.pattern[:200], ""]
    body = local_lines + skill_flags or ["- (none detected)"]
    open(os.path.join(STAGE, "LOCAL_MODEL_EXCLUDED.md"), "w").write("\n".join(head + body) + "\n")
    open(os.path.join(STAGE, "NOT_PORTED.md"), "w").write("# Hooks not ported (script outside the ported tree; later layers or host-only)\n\n" + "\n".join(not_ported or ["- (none)"]) + "\n")
    open(os.path.join(STAGE, "SECRETS_DROPPED.md"), "w").write("# Files dropped by the secret filter (names only)\n\n" + "\n".join(dropped or ["- (none)"]) + "\n")
    os.makedirs(os.path.join(GUEST, ".mgd"), exist_ok=True)
    for n in ("LOCAL_MODEL_EXCLUDED.md", "NOT_PORTED.md"):
        shutil.copy(os.path.join(STAGE, n), os.path.join(GUEST, ".mgd", n))


def build_data_image():
    build = os.path.join(STAGE, "build")
    shutil.rmtree(build, ignore_errors=True)
    shutil.copytree(GUEST, build, symlinks=True)
    # brain disk (vdc) is mounted on .brain; the RL2/unified.db paths the hooks expect point into it
    os.makedirs(os.path.join(build, ".brain"))
    for link, target in ((".local/share/agentzero", "/home/mg/.brain/agentzero"), (".local/share/rl2-embed", "/home/mg/.brain/rl2-embed"),
                         (".claude/star/rl2", "/home/mg/.brain/rl2"), (".local/share/gwt-immune", "/home/mg/.brain/gwt-immune")):
        os.makedirs(os.path.dirname(os.path.join(build, link)), exist_ok=True)
        os.symlink(target, os.path.join(build, link))
    os.makedirs(os.path.join(build, "home"))  # shim: /home/mg inside the image resolves to the disk root, so path checks on the raw image work
    os.symlink("..", os.path.join(build, "home", "mg"))
    key = os.path.join(MGD_HOME, "secret", "omni.key")
    if os.path.isfile(key):
        sd = os.path.join(build, ".secret")
        os.makedirs(sd, mode=0o700, exist_ok=True)
        shutil.copy(key, os.path.join(sd, "omni.key"))
        os.chmod(os.path.join(sd, "omni.key"), 0o600)
    else:
        say("WARN omni.key missing")
    # DB bridge token (host ~/mgd/secret/db.token -> /home/mg/.secret/db.token, both 0600; the value is never printed). Without the file mgd-dbd exits.
    dbt = os.path.join(MGD_HOME, "secret", "db.token")
    if os.path.isfile(dbt):
        sd = os.path.join(build, ".secret")
        os.makedirs(sd, mode=0o700, exist_ok=True)
        shutil.copy(dbt, os.path.join(sd, "db.token"))
        os.chmod(os.path.join(sd, "db.token"), 0o600)
        say("db.token staged (0600)")
    # vault (Gabriel's order 2026-12-11: filled vault directly in the VM; host ~/mgd/secret/frankenstein-tresor.vault = `tresor_suche.py --seal` of the host vault, stdlib format because the guest has no gpg). Off switch: touch ~/mgd/secret/TRESOR_SYNC_AUS
    tv = os.path.join(MGD_HOME, "secret", "frankenstein-tresor.vault")
    if os.path.isfile(tv) and not os.path.exists(os.path.join(MGD_HOME, "secret", "TRESOR_SYNC_AUS")):
        sd = os.path.join(build, ".secret")
        os.makedirs(sd, mode=0o700, exist_ok=True)
        shutil.copy(tv, os.path.join(sd, "frankenstein-tresor.vault"))
        os.chmod(os.path.join(sd, "frankenstein-tresor.vault"), 0o600)
        say("frankenstein-tresor.vault staged (0600)")
    # cameras (Andreas 2026-12-10: all cameras into Machine God, credentials copy approved in chat): credentials, allow-list, approvals, switch
    cz = os.path.join(MGD_HOME, "secret", "kamera.json")
    ct = os.path.join(MGD_HOME, "cam", "targets.json")
    if os.path.isfile(cz) and os.path.isfile(ct) and not os.path.exists(os.path.join(MGD_HOME, "cam", "SYNC_AUS")):
        sd = os.path.join(build, ".secret")
        os.makedirs(sd, mode=0o700, exist_ok=True)
        shutil.copy(cz, os.path.join(sd, "kamera.json"))
        os.chmod(os.path.join(sd, "kamera.json"), 0o600)
        kd = os.path.join(build, ".mgd", "kamera")
        os.makedirs(kd, mode=0o755, exist_ok=True)
        shutil.copy(ct, os.path.join(kd, "targets.json"))
        refs = [x["ref"] for x in json.load(open(ct))["slots"].values()]
        json.dump({"schema": "MGD_KAMERA_REGISTER/v1", "kameras": {r: {"approved": True, "by": "andreas-chat-2026-12-10", "ts": int(time.time())} for r in refs}}, open(os.path.join(kd, "register.json"), "w"), indent=1)
        open(os.path.join(kd, "AN"), "w").write("Andreas 2026-12-10: cameras on (no PTZ: host PTZ_AUS stays)\n")
        say("cameras staged: %d (credentials 0600, PTZ stays off)" % len(refs))
    img = os.path.join(MGD_HOME, "data.img")
    if os.path.exists(img):
        os.remove(img)
    with open(img, "wb") as f:
        f.truncate(8 << 30)
    env = dict(os.environ, B=build, I=img)
    p = subprocess.run(["fakeroot", "sh", "-c", 'chown -R 1000:1000 "$B" && mke2fs -q -t ext4 -L mgdata -d "$B" "$I"'],
                       env=env, capture_output=True, text=True)
    shutil.rmtree(build, ignore_errors=True)
    if p.returncode != 0:
        say("\n".join((p.stderr or p.stdout).splitlines()[-10:]))
        sys.exit(1)
    if subprocess.run(["e2fsck", "-fn", img], capture_output=True).returncode != 0:
        say("e2fsck failed on data.img")
        sys.exit(1)


def sync():
    shutil.rmtree(STAGE, ignore_errors=True)
    os.makedirs(GUEST)
    # the guest gets its OWN persona (FranKenstein, model-agnostic application), never the host's CLAUDE.md (host team, host machines, host model setup)
    persona = os.path.join(os.path.dirname(os.path.abspath(__file__)), "guest-CLAUDE.md")
    for rel in (".claude/CLAUDE.md", "CLAUDE.md"):
        copy_file(persona, os.path.join(GUEST, rel))
    for sub in ("hooks", "skills", "star"):
        copy_tree(os.path.join(SRC, ".claude", sub), os.path.join(GUEST, ".claude", sub))
    # EINS-WERDEN: the host output style FranKenstein-Kern (settings.json outputStyle) was never synced -> VM fell back to the default style. Use the VM edition of the repo.
    _os = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "guest/opt/mgd/output-styles")
    if os.path.isdir(_os):
        copy_tree(_os, os.path.join(GUEST, ".claude/output-styles"))
    # RL2 code (the generic skip of directories named rl2 is meant for the huge state dir star/rl2, not for the code)
    copy_tree(os.path.join(SRC, ".claude/star/modules/rl2"), os.path.join(GUEST, ".claude/star/modules/rl2"), skip_dirs={"__pycache__", ".git"})
    mem_dst = os.path.join(GUEST, ".claude/projects/-home-mg-workspace/memory")
    if os.path.isdir(MEMORY_SRC):
        copy_tree(MEMORY_SRC, mem_dst, skip_dirs=set())
    else:
        say("WARN memory source not found: %s" % MEMORY_SRC)
        os.makedirs(mem_dst, exist_ok=True)
    # EINS2: memory is per Claude project dir (~/.claude/projects/<cwd-name>/memory); MEMORY_SRC above is ONE of them (the one named after HOST_HOME). Further host project dirs
    # (e.g. -home-andreas-ANDREAS-PC-PRIVAT-Bauprojekte-...-Feldkirchen-Au = 143 files, -seimensch-redesign 34, -andreas-claude 10) never reached the guest.
    # They are copied as sub-trees mem_dst/projekte/<project-dir>/ (same secret filter in copy_file). MGD_MEMORY_EXTRA=0 switches it off, MGD_MEMORY_EXTRA=a,b limits it (substrings).
    _extra = os.environ.get("MGD_MEMORY_EXTRA", "1")
    if _extra != "0":
        _pr = os.path.join(SRC, ".claude/projects")
        for _d in sorted(os.listdir(_pr)) if os.path.isdir(_pr) else []:
            _m = os.path.join(_pr, _d, "memory")
            if _d == _memory_project or not os.path.isdir(_m) or os.path.islink(_m):
                continue
            if _extra not in ("1", "") and not any(x and x in _d for x in _extra.split(",")):
                continue
            if not any(f.endswith(".md") for _, _, fs in os.walk(_m) for f in fs):
                continue
            copy_tree(_m, os.path.join(mem_dst, "projekte", _d), skip_dirs=set())
    settings, kept, local_lines, not_ported = filter_settings()
    os.makedirs(os.path.join(GUEST, ".claude"), exist_ok=True)
    json.dump(settings, open(os.path.join(GUEST, ".claude/settings.json"), "w"), indent=2)
    skill_flags = []
    sk = os.path.join(GUEST, ".claude/skills")
    for name in sorted(os.listdir(sk)) if os.path.isdir(sk) else []:
        hits = [h for dp, _, fns in os.walk(os.path.join(sk, name)) for fn in fns for h in lm.scan_file(os.path.join(dp, fn))]
        if hits:
            skill_flags.append("- skill %s: %s (kept, flagged)" % (name, hits[0]))
    write_reports(local_lines, not_ported, skill_flags)
    try:   # pre-answer the CLI's "use this API key?" prompt (its default answer is No, which would bypass the omnipool): store the key's last 20 chars, never the key
        okey = open(os.path.join(os.environ.get("MGD_HOME", os.path.expanduser("~/mgd")), "secret", "omni.key")).read().strip()
    except OSError:
        okey = ""
    json.dump({"hasCompletedOnboarding": True, "theme": "dark", "customApiKeyResponses": {"approved": [okey[-20:]] if okey else [], "rejected": []}, "projects": {
        "/home/mg": {"hasTrustDialogAccepted": True, "allowedTools": []},
        "/home/mg/workspace": {"hasTrustDialogAccepted": True, "allowedTools": []}}}, open(os.path.join(GUEST, ".claude.json"), "w"), indent=2)
    for d in ("workspace", ".machine-god", ".config/machine-god", ".local/share"):
        os.makedirs(os.path.join(GUEST, d), exist_ok=True)
    # Andreas 2026-12-09 "Ja": Mund draft (free model, knowledge questions only) and rolling summary ON from boot (mgd_vorraum / mgd_verlauf read these two files in ~/.machine-god/vorfilter, see docs/umzug/weitere-vorstufen.md)
    os.makedirs(os.path.join(GUEST, ".machine-god", "vorfilter"), exist_ok=True)
    for flag in ("MUND_AN", "VERLAUF_AN"):
        open(os.path.join(GUEST, ".machine-god", "vorfilter", flag), "w").close()
    nskills = len([d for d in os.listdir(sk)]) if os.path.isdir(sk) else 0
    say("hooks kept=%d excluded=%d not_ported=%d skills=%d files=%d bytes=%d secret_files_dropped=%d" % (
        kept, len(local_lines), len(not_ported), nskills, stats["files"], stats["bytes"], stats["secrets_dropped"]))
    build_data_image()
    say("SYNC_DONE")


def audit():
    sj = os.path.join(GUEST, ".claude/settings.json")
    if not os.path.isfile(sj):
        say("violation: no staged config")
        say("violations: 1")
        return 1
    n = 0
    s = json.load(open(sj))
    for ev, groups in (s.get("hooks") or {}).items():
        for g in groups:
            for h in g.get("hooks", []):
                for f, snip in lm.closure_hits(h.get("command", ""), GUEST, roots=(os.path.join(GUEST, ".claude/star"),)):
                    say("violation: %s: %s: %s" % (ev, f.replace(GUEST, "~"), snip))
                    n += 1
    for snip in lm.scan_text(open(sj).read()):
        say("violation: settings.json: %s" % snip)
        n += 1
    say("violations: %d" % n)
    return 0 if n == 0 else 1


if __name__ == "__main__":
    sys.exit(audit() if "--audit" in sys.argv else sync())
