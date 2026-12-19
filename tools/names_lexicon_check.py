#!/usr/bin/env python3
"""Mechanical check of guest/opt/mgd/names_lexicon.json. Prints NAMES_LEXICON_CHECK_PASS or the failures."""
import collections, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, "..", "guest", "opt", "mgd", "names_lexicon.json")
RESERVED = {"frank", "frankenstein", "claude", "anthropic", "machine", "god", "entityos", "omega", "star", "gabriel", "immortal", "andreas"}
NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9\-' ]{1,23}$")  # same alphabet as mgd_name.NAME_RE
GENDERS = {"m", "f", "u"}
TAG_RE = re.compile(r"^[a-z]+$")


def main(path=PATH):
    errs = []
    raw = open(path, "rb").read()
    d = json.loads(raw.decode("utf-8"))
    if not isinstance(d, list):
        return ["root is not a list"]
    if len(d) != 1000:
        errs.append("count %d != 1000" % len(d))
    seen, same_lang = set(), 0
    origins = collections.Counter()
    for i, e in enumerate(d):
        if not isinstance(e, dict) or set(e) != {"name", "origin", "meaning_en", "meaning_de", "gender", "tags"}:
            errs.append("entry %d: wrong keys" % i)
            continue
        n = e["name"]
        if not all(isinstance(e[k], str) and e[k].strip() for k in ("name", "origin", "meaning_en", "meaning_de")):
            errs.append("entry %d: empty/non-string field" % i)
            continue
        if not 2 <= len(n) <= 24 or not NAME_RE.match(n):
            errs.append("%s: name length/alphabet" % n)
        if n.lower() in seen:
            errs.append("%s: duplicate" % n)
        seen.add(n.lower())
        if n.lower() in RESERVED or any(w in RESERVED for w in re.split(r"[\s\-']", n.lower())):
            errs.append("%s: reserved word" % n)
        if len(e["meaning_en"]) > 120 or len(e["meaning_de"]) > 120:
            errs.append("%s: meaning > 120" % n)
        if e["gender"] not in GENDERS:
            errs.append("%s: gender" % n)
        t = e["tags"]
        if not isinstance(t, list) or not 1 <= len(t) <= 4 or not all(isinstance(x, str) and TAG_RE.match(x) for x in t):
            errs.append("%s: tags" % n)
        if e["meaning_de"].strip().lower() == e["meaning_en"].strip().lower():
            same_lang += 1
        origins[e["origin"]] += 1
    names = [e["name"].lower() for e in d if isinstance(e, dict) and "name" in e]
    if names != sorted(names):
        errs.append("not sorted alphabetically (case-insensitive)")
    if len(origins) < 40:
        errs.append("only %d origins (<40)" % len(origins))
    for o, c in origins.items():
        if c > 0.12 * len(d):
            errs.append("origin %s has %d (> 12%%)" % (o, c))
    if d and same_lang > 0.05 * len(d):
        errs.append("German identical to English in %d entries (>5%%)" % same_lang)
    print("entries=%d origins=%d top=%s same_lang=%d" % (len(d), len(origins), origins.most_common(3), same_lang))
    return errs


if __name__ == "__main__":
    errs = main(sys.argv[1] if len(sys.argv) > 1 else PATH)
    if errs:
        print("\n".join("FAIL: " + x for x in errs[:50]))
        sys.exit(1)
    print("NAMES_LEXICON_CHECK_PASS")
