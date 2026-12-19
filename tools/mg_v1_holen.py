#!/usr/bin/env python3
"""mg_v1_holen: fetch the private repo 'Machine God v1' (Gabriel's GitHub account) into ~/machine-god-v1, read only.
The token comes from the FranKenstein vault via the staged passphrase file (the same path tresor_suche.py uses), lives in memory only,
is handed to git through environment variables (never on a command line, never written, never printed). Only names/counts are printed.
Andreas 2026-12-11: 'im Tresor sollte ein github token liegen', 'das repo liegt im github account'.
usage: mg_v1_holen.py [--liste]     --liste = only list matching repo names, clone nothing"""
import base64
import importlib.util
import json
import os
import re
import subprocess
import sys
import urllib.request

H = os.path.expanduser("~")
ZIEL = os.path.join(H, "machine-god-v1")
spec = importlib.util.spec_from_file_location("ts", os.path.join(H, ".claude", "star", "tresor_suche.py"))
src = open(spec.origin).read()
# reuse the vault functions only (everything above the argument handling), not its CLI
ns = {}
exec(compile(src.split("args = sys.argv[1:]")[0], spec.origin, "exec"), ns)
tresor = ns["first"](os.environ.get("TRESOR_DATEI"), H + "/.secret/frankenstein-tresor.vault", H + "/mgd/secret/frankenstein-tresor.vault", H + "/.secret/frankenstein-tresor.gpg", H + "/Schreibtisch/frankenstein-tresor.gpg")
pw = ns["first"](os.environ.get("TRESOR_PASSPHRASE_DATEI"), H + "/.claude/star/.tresor-passphrase", H + "/.secret/.tresor-passphrase")
if not tresor or not pw:
    sys.exit("vault or passphrase file not found; nothing done")
try:
    data = json.loads(ns["load"](tresor, pw).decode())
except Exception as e:
    sys.exit("vault could not be opened: %s" % type(e).__name__)


def walk(o):
    if isinstance(o, dict):
        yield o
        for v in o.values():
            yield from walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from walk(v)


tok = None
for d in walk(data):
    txt = json.dumps(d)
    if "github" in txt.lower():
        m = re.search(r"(github_pat_[A-Za-z0-9_]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|\b[0-9a-f]{40}\b)", txt)
        if m:
            tok = m.group(1)
            break
if not tok:
    sys.exit("no GitHub token entry found in the vault; nothing done")
data = None

req = urllib.request.Request("https://api.github.com/user/repos?per_page=100&affiliation=owner,collaborator,organization_member",
                             headers={"Authorization": "Bearer " + tok, "Accept": "application/vnd.github+json"})
try:
    repos = json.load(urllib.request.urlopen(req, timeout=25))
except Exception as e:
    sys.exit("GitHub refused the token or is unreachable: %s" % type(e).__name__)
treffer = [r for r in repos if re.search(r"machine.?god|mgd", r["full_name"], re.I)]
print("repos visible:", len(repos), "| matching:", [r["full_name"] + (" (private)" if r.get("private") else "") for r in treffer])
if "--liste" in sys.argv:
    sys.exit(0)
if not treffer:
    sys.exit("no machine-god repo visible with this token")
if os.path.exists(ZIEL) and os.listdir(ZIEL):
    sys.exit("%s exists and is not empty; refusing to overwrite" % ZIEL)
repo = next((r for r in treffer if re.search(r"v1", r["full_name"], re.I)), treffer[0])
auth = base64.b64encode(("x-access-token:" + tok).encode()).decode()
env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="http.extraheader", GIT_CONFIG_VALUE_0="Authorization: Basic " + auth)
r = subprocess.run(["git", "clone", "--depth", "1", "--no-tags", "https://github.com/%s.git" % repo["full_name"], ZIEL], env=env, capture_output=True, text=True, timeout=600)
print("clone rc=%s into %s" % (r.returncode, ZIEL))
if r.returncode:
    print((r.stderr or "").replace(tok, "***")[-300:])
else:
    # drop the credentials-free remote URL is already clean (token only in env); show size only
    out = subprocess.run(["du", "-sh", ZIEL], capture_output=True, text=True).stdout.split()
    print("size:", out[0] if out else "?")
