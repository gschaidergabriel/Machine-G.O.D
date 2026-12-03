import os, sys, sqlite3, tempfile, time, subprocess
sys.path.insert(0, __file__.rsplit('/tests/', 1)[0])
from fas import world as W
from fas.runtime import validate_state

d = tempfile.mkdtemp()
g = d + '/grid.db'
c = sqlite3.connect(g)
c.execute('CREATE TABLE f3_grid_v2_log(id INTEGER PRIMARY KEY, ts REAL, session TEXT, legacy_winner TEXT, v2_winner TEXT, abstain INTEGER, max_score REAL, thresh REAL, signals TEXT)')
now = time.time()
rows = [(1, now - 30, 's', 'G10', '', 1, .06, 4.), (2, now - 20, 's', 'G6', '', 0, 8., 4.), (3, now - 10, 's', 'G5', '', 0, 2., 4.)]
c.executemany('INSERT INTO f3_grid_v2_log VALUES (?,?,?,?,?,?,?,?,?)', [r + ('{}',) for r in rows]); c.commit(); c.close()

# 1) GRID frames: read-only, cursor, normalisation (ignition at score == thresh -> .5/.5)
assert W.grid_head(g)[0] == 3
fr, cur = W.read_frames(g, 1)
assert cur == 3 and [f['step'] for f in fr] == [2, 3]
assert fr[0] == {'winner': 'G6', 'abstain': False, 'max_score': 1.0, 'thresh': .5, 'step': 2}, fr[0]
assert fr[1]['max_score'] == .25 and fr[1]['winner'] == 'G5'
assert W.read_frames(d + '/missing.db', 0) == ([], 0), 'missing db must not raise'
assert W.read_frames(g, 3) == ([], 3)
before = os.stat(g).st_mtime_ns
W.read_frames(g, 0); W.grid_head(g)
assert os.stat(g).st_mtime_ns == before, 'GRID db must be opened read-only'

# 2) health checks with injected probes: failing units name the unit, unknown stays unknown
def fake_run(failed):
    def run(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 0, stdout=''.join(f'{u} loaded failed failed x\n' for u in failed), stderr='')
    return run
ok = W.checks(grid_db=g, pool_url=None, now=now, run=fake_run([]))
ids = {x['id']: x for x in ok}
assert {'units_failed', 'disk', 'mem', 'load', 'grid_live'} <= set(ids), ids
assert ids['units_failed']['ok'] is True and ids['units_failed']['value'] == 0
assert ids['grid_live']['ok'] is True
assert all(x['ok'] in (True, False, None) for x in ok)
bad = W.checks(grid_db=g, pool_url=None, now=now, run=fake_run(['vps-backup-small.service']))
assert {x['id']: x for x in bad}['units_failed']['ok'] is False
assert W.failing(bad) == ['units_failed:vps-backup-small.service']
stale = {x['id']: x for x in W.checks(grid_db=g, pool_url=None, now=now + 7200, run=fake_run([]))}
assert stale['grid_live']['ok'] is None, 'an idle GRID is unknown, not a failure'
def boom(cmd, **kw): raise OSError('no systemctl')
assert {x['id']: x for x in W.checks(grid_db=g, pool_url=None, now=now, run=boom)}['units_failed']['ok'] is None

# 3) world -> FAS state: valid schema, pass == verified revision, fail == new revision, own memory kept
base = {'revision': 'w-ok', 'verified': ['w-ok'], 'test': {'id': 'world-health', 'revision': 'w-ok', 'status': 'unknown'},
        'heard': None, 'memory': {'failure': 'x1'}, 'failures': [], 'outbox': []}
sp = W.world_state(ok, base); validate_state(sp)
assert sp['test'] == {'id': 'world-health', 'revision': 'w-ok', 'status': 'pass'} and sp['revision'] == sp['verified'][-1] == 'w-ok'
sf = W.world_state(bad, base); validate_state(sf)
assert sf['test']['status'] == 'fail' and sf['revision'] != 'w-ok' and sf['revision'] == sf['test']['revision']
assert sf['revision'] == W.world_state(bad, sp)['revision'], 'revision is a pure function of the failing set'
assert sf['memory'] == {'failure': 'x1'} and sf['verified'] == ['w-ok']
su = W.world_state([{'id': 'disk', 'ok': None, 'value': None}], base)
assert su['test']['status'] == 'unknown'; validate_state(su)

# 4) evidence and surprise
ev = W.evidence(bad)
assert all(k in W.CONCEPTS and 0 <= v <= 1 for k, v in ev.items()) and ev.get('failure', 0) > 0
assert W.evidence(ok).get('failure', 0) == 0
assert W.surprise([], []) == 0. and W.surprise(['a'], ['a']) == 0. and W.surprise([], ['a']) == 1.
assert W.surprise(['a', 'b'], ['a']) == .5
print('C15 world: GRID frames read-only + normalised, health checks honest (unknown != fail), state mapping valid')
