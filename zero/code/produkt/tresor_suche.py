#!/usr/bin/env python3
"""Search the FranKenstein vault by name; prints url/konto/status + sha8 + length, NEVER the secret.
Usage: tresor_suche.py [word ...]         (all words must appear in url+konto, case-insensitive)
       tresor_suche.py --seal OUT.vault   (host: re-encrypt the gpg vault into the stdlib format below)
Formats: .gpg (needs gpg) and .vault = b"MGDVAULT1\\n"+salt16+nonce16+ct+tag32, stdlib only (the VM has no gpg/openssl/cryptography):
key=PBKDF2-SHA256(pass,salt,200000)->64B (enc|mac); keystream=HMAC-SHA256(enc,nonce|ctr); tag=HMAC-SHA256(mac,salt|nonce|ct), checked before decrypting.
Env: TRESOR_DATEI, TRESOR_PASSPHRASE_DATEI. Exit 2 = file missing, 3 = decrypt failed."""
import hashlib, hmac, json, os, subprocess, sys
H = os.path.expanduser("~"); MAGIC = b"MGDVAULT1\n"
def first(*c): return next((p for p in c if p and os.path.isfile(p)), None)
def keys(pw, salt):
    k = hashlib.pbkdf2_hmac("sha256", pw, salt, 200000, 64); return k[:32], k[32:]
def xor(enc, nonce, data):
    ks = b"".join(hmac.new(enc, nonce + i.to_bytes(8, "big"), hashlib.sha256).digest() for i in range(len(data) // 32 + 1))
    return bytes(a ^ b for a, b in zip(data, ks))
def seal(plain, pw):
    salt, nonce = os.urandom(16), os.urandom(16); enc, mac = keys(pw, salt); ct = xor(enc, nonce, plain)
    return MAGIC + salt + nonce + ct + hmac.new(mac, salt + nonce + ct, hashlib.sha256).digest()
def unseal(blob, pw):
    salt, nonce, ct, tag = blob[10:26], blob[26:42], blob[42:-32], blob[-32:]; enc, mac = keys(pw, salt)
    if not hmac.compare_digest(tag, hmac.new(mac, salt + nonce + ct, hashlib.sha256).digest()): raise ValueError("bad tag")
    return xor(enc, nonce, ct)
def load(t, p):
    blob = open(t, "rb").read()
    if blob.startswith(MAGIC): return unseal(blob, open(p, "rb").read().strip())
    r = subprocess.run(["gpg", "--batch", "--quiet", "--pinentry-mode", "loopback", "--passphrase-file", p, "-d", t], capture_output=True)
    if r.returncode: raise ValueError("gpg failed")
    return r.stdout
args = sys.argv[1:]; out = args[1] if args[:1] == ["--seal"] and len(args) > 1 else None
t = first(os.environ.get("TRESOR_DATEI"), H+"/.secret/frankenstein-tresor.vault", H+"/.secret/frankenstein-tresor.gpg", H+"/Schreibtisch/frankenstein-tresor.gpg", H+"/Desktop/frankenstein-tresor.gpg")
p = first(os.environ.get("TRESOR_PASSPHRASE_DATEI"), H+"/.claude/star/.tresor-passphrase", H+"/.tresor-passphrase")
if not (t and p): sys.exit(2)
try: plain = load(t, p)
except Exception: sys.exit(3)
if out:
    open(out, "wb").write(seal(plain, open(p, "rb").read().strip())); os.chmod(out, 0o600); sys.exit(0)
words = [w.lower() for w in args]; es = json.loads(plain)["eintraege"]; hits = 0
for e in es:
    if all(w in ("%s %s" % (e.get("url"), e.get("konto"))).lower() for w in words):
        s = e.get("secret") or ""; hits += 1
        print("%s\t%s\t%s\tsha8:%s\tlen:%d" % (e.get("url"), e.get("konto"), e.get("status"), hashlib.sha256(s.encode()).hexdigest()[:8], len(s)))
print("# %d of %d entries; secrets never printed" % (hits, len(es)), file=sys.stderr)
