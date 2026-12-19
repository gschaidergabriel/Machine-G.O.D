import os, sys, sqlite3, tempfile, time
d = tempfile.mkdtemp()
G = d + '/grid.db'
os.environ.update(MG_FASGWT_DB=d + '/w.sqlite', MG_FASGWT_ECA_DB=d + '/e.sqlite', MG_FASGWT_WORLD='1', MG_FASGWT_GRID_DB=G)
sys.path.insert(0, __file__.rsplit('/tests/', 1)[0])
c = sqlite3.connect(G)
c.execute('CREATE TABLE f3_grid_v2_log(id INTEGER PRIMARY KEY, ts REAL, session TEXT, legacy_winner TEXT, v2_winner TEXT, abstain INTEGER, max_score REAL, thresh REAL, signals TEXT)')
row = lambda i, w, a, s: c.execute('INSERT INTO f3_grid_v2_log VALUES (?,?,?,?,?,?,?,?,?)', (i, time.time(), 's', w, '', a, s, 4., '{}')) and c.commit()
row(1, 'G10', 1, .1); row(2, 'G9', 0, 6.)
import server
from fas.eca import unresolved
from fas.selfmodel import verify

FAIL = [{'id': 'units_failed', 'ok': False, 'value': 1, 'units': ['vps-backup-small.service']}, {'id': 'disk', 'ok': True, 'value': 50.}]
OK = [{'id': 'units_failed', 'ok': True, 'value': 0, 'units': []}, {'id': 'disk', 'ok': True, 'value': 50.}]
TERMINAL = {'STABLE', 'STALLED', 'BUDGET_EXHAUSTED', 'CYCLE'}

def settle(o, n=120):
    for _ in range(n):
        if o.eca_verdict() in TERMINAL:
            break
        o._last_eca_eval = 0.
        o.eca_tick()
    return o.eca_verdict()

o = server.Organ()
assert o.world is True
assert o.grid_frames_seen == 0, 'GRID history before start must not be replayed'
row(3, 'G5', 0, 9.)
o.world_tick(checks=OK)
assert o.grid_frames_seen == 1, 'one new real GRID frame -> one observation'
assert o.eca.state['test'] == {'id': 'world-health', 'revision': 'w-ok', 'status': 'pass'}

# a real failing check: the organ does what its capabilities allow (record + remember), then stalls on the part it may not do
o.world_tick(checks=FAIL)
assert settle(o) == 'STALLED', o.eca_verdict()
s = o.eca.state
assert unresolved(s) == 1 and s['test']['status'] == 'fail'
assert s['memory'].get('failure') == 'world-health' and {'id': 'world-health', 'revision': s['revision']} in s['failures']
rep = o.self_report(); by = {x['id']: x for x in rep}
assert by['real_grid_state_mapped']['value'] is True and by['synthetic_state']['value'] is False
assert by['world_status']['value'] == 'fail'
assert by['world_failing']['value'] == 'units_failed:vps-backup-small.service'
assert by['unresolved']['value'] == 1 and by['unresolved_reason']['value'] == 'restore_needs_authority'
assert verify(rep, o) == [], 'every OBSERVED claim must re-verify against the live organ'
assert any(m['verdict'] == 'STALLED' for m in o.moments_list()), 'the STALLED moment is sealed'

# the world heals (someone with authority fixed it): no restore needed, the organ settles STABLE
o.world_tick(checks=OK)
assert settle(o) == 'STABLE', o.eca_verdict()
by = {x['id']: x for x in o.self_report()}
assert by['world_status']['value'] == 'pass' and by['unresolved']['value'] == 0 and by['unresolved_reason']['value'] == 'none'
assert {m['verdict'] for m in o.moments_list()} >= {'STALLED', 'STABLE'}
assert o.eca.state['memory'].get('failure') == 'world-health', 'a world change must keep what the organ remembered'

# the real loop: frames every 5 s, health checks at most every 30 s (systemctl is not polled per tick)
calls = []
server.W.checks = lambda **kw: calls.append(1) or OK
o._last_world = o._last_frames = 0.
for k in range(3):
    o._last_frames = 0.
    o.tick()
assert len(calls) == 1, calls

# unchanged world: no new external observation, no busy loop
n = o.eca.n
for _ in range(5):
    o.world_tick(checks=OK)
assert o.eca.n == n, 'an unchanged world must not wake the ECA'

# restart: measured state restored, cursor starts at the head (no replay)
o2 = server.Organ()
assert o2.world and o2.eca.state['test']['id'] == 'world-health' and o2.grid_frames_seen == 0
row(4, 'G6', 0, 5.)
o2.world_tick(checks=OK)
assert o2.grid_frames_seen == 1
print('C16 world server: real GRID frames feed the organ, real failure -> STALLED with named reason, healed -> STABLE, moments sealed')
