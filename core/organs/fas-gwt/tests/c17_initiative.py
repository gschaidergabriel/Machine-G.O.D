import os, sys, sqlite3, tempfile, subprocess
sys.path.insert(0, __file__.rsplit('/tests/', 1)[0])
import initiative as I

d = tempfile.mkdtemp()
DAY = 86400.
st = lambda verdict, failing, status='fail': {'eca': {'verdict': verdict, 'n': 10}, 'world': {'on': True, 'status': status, 'failing': failing}}
A = ['units_failed:vps-backup-small.service']

# 1) pure decision: a NEW real failure -> diagnose + reflect, once
s0 = I.fresh_state()
acts, s1 = I.decide(s0, st('STALLED', A), now=1000.)
assert ('diagnose', 'units_failed:vps-backup-small.service') in acts and ('reflect', 'STALLED') in acts, acts
acts, s2 = I.decide(s1, st('STALLED', A), now=1010.)
assert acts == [], 'same failing set again must not re-trigger'
acts, s3 = I.decide(s2, st('RUNNING', A), now=1020.)
assert acts == [], 'RUNNING is not a transition worth acting on'
acts, s3 = I.decide(s3, st('STALLED', A), now=1030.)
assert acts == [], 'a re-wake back to the same STALLED is not new'
# 2) healed -> resolved + reflect
acts, s4 = I.decide(s3, st('STABLE', [], 'pass'), now=1040.)
assert ('resolved', 'units_failed:vps-backup-small.service') in acts and ('reflect', 'STABLE') in acts, acts
acts, s5 = I.decide(s4, st('STABLE', [], 'pass'), now=1050.)
assert acts == []
# 2b) a healthy world flipping STABLE<->CYCLE with the same (empty) failing set is not news; a different failing set still is
acts, s5b = I.decide(s5, st('CYCLE', [], 'pass'), now=1055.)
assert acts == [], acts
acts, s5c = I.decide(s5b, st('STABLE', [], 'pass'), now=1056.)
assert acts == [], acts
acts, _ = I.decide(s5c, st('STALLED', A), now=1057.)
assert ('diagnose', 'units_failed:vps-backup-small.service') in acts and ('reflect', 'STALLED') in acts, acts
# 3) organ unreachable / garbage: nothing, never raises
for bad in (None, {}, {'eca': {}}, 'x'):
    acts, _ = I.decide(s5, bad, now=1060.)
    assert acts == []
# 4) daily caps: diagnose <= 6/day, reflect <= 12/day, reset next day
s = I.fresh_state(); n_diag = n_ref = 0
for k in range(20):
    acts, s = I.decide(s, st('STALLED', [f'disk{k}']), now=5000. + k)
    n_diag += sum(a[0] == 'diagnose' for a in acts); n_ref += sum(a[0] == 'reflect' for a in acts)
    acts, s = I.decide(s, st('STABLE', [], 'pass'), now=5000. + k + .5)
    n_ref += sum(a[0] == 'reflect' for a in acts)
assert n_diag == 6 and n_ref == 12, (n_diag, n_ref)
acts, s = I.decide(s, st('STALLED', ['disk99']), now=5000. + DAY)
assert ('diagnose', 'disk99') in acts, 'caps reset on the next day'
# 5) redaction: nothing key-like reaches the free pool
FAKE = 'sk' + '-abcdef0123456789abcdef0123'  # built at runtime so secret scanners do not flag the fixture
txt = I.redact('ok line\nAuthorization: Bearer ' + FAKE + '\ntoken=Zm9vYmFyYmF6cXV4MTIzNDU2Nzg5MA== path /home/x\napi_key: 1234567890abcdef1234567890abcdef')
assert 'sk-abcdef' not in txt and 'Zm9vYmFy' not in txt and '1234567890abcdef1234' not in txt and 'ok line' in txt and '/home/x' in txt, txt
# 6) facts are read-only commands only, unit names from the token, journal for failed units
seen = []
def fake_run(cmd, **kw):
    seen.append(cmd); return subprocess.CompletedProcess(cmd, 0, stdout='line1\nline2\n', stderr='')
f = I.collect('units_failed:vps-backup-small.service', run=fake_run)
assert 'line1' in f and any(c[:2] == ['journalctl', '--user'] and 'vps-backup-small.service' in c for c in seen), seen
assert all(c[0] in ('journalctl', 'df', 'free', 'systemctl') for c in seen), seen
assert all('restart' not in c and 'start' not in c and 'stop' not in c for c in seen if c[0] == 'systemctl')
I.collect('units_failed:bad;rm -rf /', run=fake_run)
assert not any('bad;rm -rf /' in ' '.join(c) for c in seen), 'unsafe unit names never reach a command'
# 7) one full step with fakes: rows land in the db, ask/reflect called once each, kill switch stops everything
db = d + '/u.db'; kill = d + '/OFF'; calls = []
env = dict(db=db, kill=kill, ask=lambda p: calls.append(('ask', p)) or 'diagnosis text', reflect=lambda v: calls.append(('reflect', v)) or 'reflection text', run=fake_run, notify=lambda t: calls.append(('notify', t)))
s = I.step(I.fresh_state(), st('STALLED', A), now=1000., **env)
rows = sqlite3.connect(db).execute('SELECT kind, key, text FROM mg_initiative ORDER BY id').fetchall()
assert [r[0] for r in rows] == ['diagnose', 'reflect'], rows
assert rows[0][2] == 'diagnosis text' and rows[1][2] == 'reflection text'
assert [c[0] for c in calls].count('ask') == 1 and [c[0] for c in calls].count('reflect') == 1
assert 'line1' in calls[0][1] and 'vps-backup-small' in calls[0][1], 'the diagnosis prompt carries the collected facts'
open(kill, 'w').close(); calls.clear()
I.step(I.fresh_state(), st('STALLED', ['disk']), now=2000., **env)
assert calls == [] and len(sqlite3.connect(db).execute('SELECT * FROM mg_initiative').fetchall()) == 2, 'kill switch'
os.remove(kill)
# a failing ask must not crash the step and must still record that it failed
env['ask'] = lambda p: (_ for _ in ()).throw(RuntimeError('pool down'))
I.step(I.fresh_state(), st('STALLED', ['mem']), now=3000., **env)
r = sqlite3.connect(db).execute("SELECT text FROM mg_initiative WHERE key='mem' AND kind='diagnose'").fetchone()
assert r and r[0].startswith('ERROR'), r
print('C17 initiative: organ state changes start work by themselves (diagnose/reflect/resolved), capped, read-only, redacted, kill switch')
