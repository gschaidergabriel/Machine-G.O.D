#!/usr/bin/env python3
"""Search the FranKenstein vault by name; prints url/konto/status + sha8 + length, NEVER the secret.
Usage: tresor_suche.py [word ...]   (all words must appear in url+konto, case-insensitive)
Env: TRESOR_DATEI, TRESOR_PASSPHRASE_DATEI. Exit 2 = file missing, 3 = gpg failed."""
import hashlib, json, os, subprocess, sys
H = os.path.expanduser("~")
def first(*c): return next((p for p in c if p and os.path.isfile(p)), None)
t = first(os.environ.get("TRESOR_DATEI"), H+"/Schreibtisch/frankenstein-tresor.gpg", H+"/Desktop/frankenstein-tresor.gpg")
p = first(os.environ.get("TRESOR_PASSPHRASE_DATEI"), H+"/.claude/star/.tresor-passphrase", H+"/.tresor-passphrase")
if not (t and p): sys.exit("tresor_suche: vault or passphrase file missing")
r = subprocess.run(["gpg","--batch","--quiet","--pinentry-mode","loopback","--passphrase-file",p,"-d",t], capture_output=True, text=True)
if r.returncode: sys.exit(3)
words = [w.lower() for w in sys.argv[1:]]; hits = 0; es = json.loads(r.stdout)["eintraege"]
for e in es:
    name = "%s %s" % (e.get("url") or "", e.get("konto") or "")
    if all(w in name.lower() for w in words):
        s = e.get("secret") or ""; hits += 1
        print("%s\t%s\t%s\tsha8:%s\tlen:%d" % (e.get("url"), e.get("konto"), e.get("status"), hashlib.sha256(s.encode()).hexdigest()[:8], len(s)))
print("# %d of %d entries; secrets never printed" % (hits, len(es)), file=sys.stderr)
