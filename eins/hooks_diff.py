#!/usr/bin/env python3
"""Vergleicht Host-settings.json (Hooks) mit gestagten MGD-Settings. Nur lesend. Ausgabe: Host-only / MGD-only je Ereignis+Skript."""
import json, os, re, sys
H = os.path.expanduser('~/.claude/settings.json')
M = os.path.expanduser('~/mgd/stage/home-mg/.claude/settings.json')
def key(cmd):
    toks = re.findall(r'[\w./\-]+\.(?:py|sh)(?:\s+\w[\w\-]*)?', cmd)
    t = toks[0] if toks else cmd[:60]
    parts = t.split()
    return os.path.basename(parts[0]) + (' ' + parts[1] if len(parts) > 1 else '')
def load(p):
    out = []
    for ev, l in json.load(open(p)).get('hooks', {}).items():
        for g in l:
            for x in g.get('hooks', []):
                out.append((ev, key(x.get('command', ''))))
    return out
h, m = load(H), load(M)
from collections import Counter
ch, cm = Counter(h), Counter(m)
print('HOST', len(h), 'MGD', len(m))
for k in sorted(set(ch) | set(cm)):
    if ch[k] != cm[k]:
        print('%-14s %-40s host=%d mgd=%d' % (k[0], k[1], ch[k], cm[k]))
