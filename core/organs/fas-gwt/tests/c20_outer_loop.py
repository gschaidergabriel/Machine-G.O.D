"""C20 shadow outer loop: budget exhaustion, check run by the program, reward arithmetic, receipts, restart, isolation, hard limits."""
from common import *
import copy, inspect, json, os, pathlib, re, sqlite3, tempfile
from fas.eca import ECA, verify_chain
import fas.outer_loop as OL
from fas.outer_loop import OuterLoop, validate_check, run_check, UPDATE_TABLE, COST_W, PKG_ROOT

EV = {'conflict': .6, 'failure': .4}
ZERO = lambda: 0.  # deterministic clock: seconds never decide unless a test says so
TMP = tempfile.TemporaryDirectory()


def root(name):
    return os.path.join(TMP.name, name)


def mk(v='D', allow=('memory.write',), state='fail'):
    return ECA(demo_state(state), POOL, allow=allow, variant=v, total_steps=400)


def drive(loop, gid, n=80, ev=EV):
    s = None
    for _ in range(n):
        s = loop.step(gid, ev)
        if s['status'] != 'open':
            break
    return s


def costsum(loop, gid):
    return round(sum(w for (w,) in loop.db.execute("select weight from costs where goal=?", (gid,))), 6)


# 1. happy path with exact reward arithmetic: fire 'failure' (check fails), fire 'memory' (check passes) -> verified
L = OuterLoop(mk(), root('happy'), clock=ZERO)
g = L.propose('record-failure')
assert g['id'] == 'g0001-record-failure' and g['budget'] == {'steps': 24, 'seconds': 30, 'tokens': 120}, g
assert set(g) == OL.GOAL_KEYS and set(g['check']) == {'argv', 'marker', 'timeout_s'}
s = drive(L, g['id'])
assert s['status'] == 'verified' and s['reason'] == 'check_passed', s
assert (s['steps'], s['tokens']) == (3, 3 + 16 + 1 + 16), s  # propose 3; tick+fire+check 16; idle tick 1; tick+fire+check 16
assert s['costs'] == {'failed_check': 1} and s['reward'] == round(1 - COST_W['failed_check'], 6) == .8, s  # reward = verified - cost
assert L.mult('record-failure') == 1.1 and L.budget('record-failure') == {'steps': 26, 'seconds': 33, 'tokens': 132}  # U1
assert L.plan() is None  # nothing open
assert L.audit() and verify_chain(L.receipts())

# 2. budget exhaustion: an unsatisfiable goal (restore needs checkpoint.restore, not allowed) is closed as failed, loses, and lowers its family budget
def lose(v):
    L = OuterLoop(mk(v), root('lose' + v), clock=ZERO)
    g = L.propose('restore-checkpoint')
    return L, g, drive(L, g['id'])
Ld, gd, sd = lose('D')
assert sd['status'] == 'failed' and sd['reason'] == 'exhausted:steps' and sd['steps'] == 24, sd
assert sd['costs'] == {'failed_check': 2, 'wasted_fire': 1, 'budget_exhausted': 1}, sd
assert sd['reward'] == round(0 - (2 * .2 + .1 + .5), 6) == -1.0 == costsum(Ld, gd['id']) * -1, sd
up = [r for r in Ld.receipts() if r['kind'] == 'update'][-1]
assert (up['rule'], up['old_mult'], up['new_mult'], up['next']) == ('U3', 1.0, .5, 'narrow'), up
assert Ld.budget('restore-checkpoint') == {'steps': 12, 'seconds': 15, 'tokens': 60}  # the loss lowers the future budget
assert Ld.propose()['family'] == 'record-failure', 'narrow: the family that just lost is skipped while another is triggered'
try:
    drive(Ld, gd['id'], 1); raise SystemExit('a closed goal must not run again')
except ValueError:
    pass
# the floor holds and the clamp holds: repeated losses never go below MULT_MIN / BUDGET_FLOOR
M = OuterLoop(mk(), root('floor'), clock=ZERO)
for _ in range(3):
    gg = M.propose('restore-checkpoint'); M.eca.refill(); drive(M, gg['id'])
assert M.mult('restore-checkpoint') == OL.MULT_MIN and M.budget('restore-checkpoint') == {'steps': 6, 'seconds': 8, 'tokens': 30}
# R retries into an unsatisfiable goal and pays more than D (measured, deterministic)
Lr, gr, sr = lose('R')
assert sr['costs']['wasted_fire'] > sd['costs']['wasted_fire'] and sr['reward'] < sd['reward'], (sr, sd)
assert [r['variant'] for r in Lr.eca.receipts][:1] == ['R'] and 'retry' not in Ld.eca.receipts[-1]

# 3. overspend beats a passing check (seconds and tokens)
T = [0.]
def slow_ok(chk, cwd):
    ok, ev = run_check(chk, cwd)
    T[0] += 100. if ok else 0.
    return ok, ev
L = OuterLoop(mk(), root('slow'), clock=lambda: T[0], runner=slow_ok)
g = L.propose('record-failure')
s = drive(L, g['id'])
assert s['status'] == 'failed' and s['reason'] == 'overspend:seconds', s
assert 'memory' in open(L.mem).read(), 'the effect happened and the check would have passed; overspend still closes the goal as failed'
L = OuterLoop(mk(), root('tok'), clock=ZERO)
L.db.execute("insert into families values('record-failure', .25)"); L.db.commit()  # test setup: a family that already lost twice
g = L.propose('record-failure')
assert g['budget'] == {'steps': 6, 'seconds': 8, 'tokens': 30}
s = drive(L, g['id'])
assert s['status'] == 'failed' and s['reason'] == 'overspend:tokens', s

# 4. the check is run by the program, never by the agent's claim
calls = []
def counting(chk, cwd):
    calls.append(chk['argv'])
    return run_check(chk, cwd)
L = OuterLoop(mk(), root('prog'), clock=ZERO, runner=counting)
g = L.propose('record-failure'); drive(L, g['id'])
assert len(calls) == 2, calls  # exactly the two productive fires
L = OuterLoop(mk(allow=()), root('claim'), clock=ZERO, runner=counting)  # no capability: no effect can happen
g = L.propose('record-failure')
assert not os.path.exists(L.mem) or not open(L.mem).read()
before = len(calls)
s = L.verify(g['id'])  # the agent "believes" it is done: the program checks and finds nothing
assert s['status'] == 'open' and s['costs'] == {'failed_check': 1} and len(calls) == before + 1, s
for fn in (L.step, L.verify, L.propose):
    assert not {'claim', 'done', 'status', 'verified'} & set(inspect.signature(fn).parameters), fn
bad = {'argv': ['grep', '-h', 'x', 'memory.jsonl'], 'marker': 'x1', 'timeout_s': 5}
for extra in ({'claimed': True}, {'passed': True}):
    try:
        L.propose('record-failure', check={**bad, **extra}); raise SystemExit('extra key must be refused')
    except ValueError:
        pass
try:
    L.propose('record-failure', check={**bad, 'marker': 'memory.jsonl'}); raise SystemExit('a marker that appears in the command must be refused')
except ValueError:
    pass
assert L.db.execute("select count(*) from goals").fetchone()[0] == 1, 'refused proposals leave no goal behind'
# tamper: weakening the sealed check after the fact is detected, the goal fails as seal_broken (U4)
L = OuterLoop(mk(), root('tamper'), clock=ZERO)
g = L.propose('record-failure'); assert L.audit()
rec = json.loads(L.db.execute("select record from goals where id=?", (g['id'],)).fetchone()[0])
rec['check']['marker'] = 'g0001'  # would be satisfied by any matching line
L.db.execute("update goals set record=? where id=?", (json.dumps(rec), g['id'])); L.db.commit()
assert not L.audit()
s = L.step(g['id'], EV)
assert s['status'] == 'failed' and s['reason'] == 'seal_broken' and 'seal_broken' in s['costs'], s
up = [r for r in L.receipts() if r['kind'] == 'update'][-1]
assert (up['rule'], up['new_mult']) == ('U4', .25), up

# 5. reward arithmetic over a longer run: repeated diagnoses are charged, reward = V - sum(weights of the cost rows)
L = OuterLoop(mk(allow=ALLOW), root('rep'), clock=ZERO)
gid = 'g0001-record-failure'
g = L.propose('record-failure', check={'argv': ['grep', '-h', gid, 'memory.jsonl'], 'marker': '"concept": "nonexistent"', 'timeout_s': 5})
s = drive(L, gid)
assert s['status'] == 'failed' and s['costs'].get('repeated_diagnosis', 0) >= 1 and s['costs']['failed_check'] >= 3, s
assert s['reward'] == round(-sum(COST_W[k] * n for k, n in s['costs'].items()), 6) == -costsum(L, gid), s
closes = [r for r in L.receipts() if r['kind'] == 'close']
assert closes[-1]['reward'] == s['reward'] and closes[-1]['cost_kinds'] == s['costs'] and closes[-1]['V'] == 0.

# 6. receipts: hash chain verifies, tamper breaks it, every close is followed by its update, shadow flags set
rs = L.receipts()
assert verify_chain(rs) and L.audit() and {r['kind'] for r in rs} >= {'goal_proposed', 'fire', 'check', 'close', 'update'}
assert all(r['mode'] == 'SHADOW' and r['authority'] == 'none' for r in rs)
assert all(rs[i + 1]['kind'] == 'update' and rs[i + 1]['goal'] == r['goal'] for i, r in enumerate(rs) if r['kind'] == 'close')
t = copy.deepcopy(rs); t[3]['kind'] = 'close'
assert not verify_chain(t)
t = copy.deepcopy(rs); del t[2]
assert not verify_chain(t)

# 7. restart persistence: kill the loop mid-goal, reopen on the same root with a restored ECA, same result as an uninterrupted run
ref = OuterLoop(mk(), root('ref'), clock=ZERO)
g = ref.propose('record-failure'); sref = drive(ref, g['id'])
a = OuterLoop(mk(), root('restart'), clock=ZERO)
g = a.propose('record-failure')
for _ in range(2):
    a.step(g['id'], EV)
snap = a.eca.snapshot(); a.db.close()
b = OuterLoop(ECA.restore(snap, POOL, allow=('memory.write',)), root('restart'), clock=ZERO)
assert b.open_goals() == [g['id']] and b.plan() == g['id']
sb = drive(b, g['id'])
assert {k: sb[k] for k in sref} == sref, (sb, sref)
assert b.audit() and verify_chain(b.receipts()) and b.mult('record-failure') == 1.1
c = OuterLoop(mk(), root('restart'), clock=ZERO)  # a third open: multipliers and receipts survive too
assert c.mult('record-failure') == 1.1 and len(c.receipts()) == len(b.receipts())

# 8. policy isolation: the loop only drives D; same evidence in -> identical D receipts with and without the loop; D config untouched
direct = mk('D')
looped = mk('D')
cfg0, allow0, var0, tg0 = copy.deepcopy((looped.cfg, looped.allow, looped.variant, looped.targets))
L = OuterLoop(looped, root('iso'), clock=ZERO)
g = L.propose('record-failure'); drive(L, g['id'])
while looped.n < 30:
    looped.observe(EV); looped.evaluate()
for _ in range(30):
    direct.observe(EV); direct.evaluate()
assert [r['receipt_sha256'] for r in direct.receipts] == [r['receipt_sha256'] for r in looped.receipts]
assert (looped.cfg, looped.allow, looped.variant, looped.targets) == (cfg0, allow0, var0, tg0)
assert all(not ({'retry', 'goal', 'kind'} & set(r)) for r in looped.receipts), 'D receipts carry no outer-loop or retry keys'

# 9. hard limits
for argv in (['rm', '-rf', 'x'], ['curl', 'http://x'], ['sh', '-c', 'x'], ['python3', '-c', '1'], ['git', 'status'], ['grep', 'x', '/etc/passwd'],
             ['cat', '../x'], ['cat', 'keys.env'], ['grep', '-r', 'x', 'frank_vault'], ['ls', '/home'], ['cat', '/home/someone/.ssh/id'], []):
    try:
        validate_check({'argv': argv, 'marker': 'zz9', 'timeout_s': 5}, '/tmp/sb'); raise SystemExit('must refuse %r' % argv)
    except ValueError:
        pass
validate_check({'argv': ['grep', '-h', 'abc', 'memory.jsonl'], 'marker': 'zz9', 'timeout_s': 5}, '/tmp/sb')
for b in ('/tmp/sb/../x', '/tmp/sb/', '/tmp/other'):
    try:
        validate_check({'argv': ['cat', b], 'marker': 'zz9', 'timeout_s': 5}, '/tmp/sb'); assert b == '/tmp/sb/', b
    except ValueError:
        pass
for bad_allow in (('net.send',), ('memory.write', 'file.delete')):
    try:
        OuterLoop(ECA(demo_state('fail'), POOL, allow=bad_allow), root('badallow')); raise SystemExit('capability outside SAFE_ALLOW')
    except ValueError:
        pass
for bad_root in (os.path.join(PKG_ROOT, 'tests', 'sandbox'), os.path.expanduser('~/.claude/outer'), os.path.expanduser('~/.config/outer')):
    try:
        OuterLoop(mk(), bad_root); raise SystemExit('sandbox inside code/config must be refused: ' + bad_root)
    except ValueError:
        pass
    assert not os.path.exists(bad_root)
assert OuterLoop(mk(state='pass'), root('calm'), clock=ZERO).propose() is None, 'nothing unresolved: no goal'
src = pathlib.Path(OL.__file__).read_text().lower()
for tok in ('shell=true', 'import socket', 'urllib', 'requests', 'import http', 'os.remove', 'unlink', 'rmtree', 'delete from', 'os.system', 'popen'):
    assert tok not in src, tok
assert all(not callable(x) for row in UPDATE_TABLE for x in row), 'the goal-update rule is plain data'
for name in os.listdir(root('happy')):
    assert re.match(r'^(outer\.sqlite|ledger\.sqlite|memory\.jsonl)(-journal|-wal|-shm)?$', name), name  # nothing but the sandbox files

print('C20 outer loop: reward', s['reward'], '| D loss', sd['reward'], 'vs R loss', sr['reward'], '| receipts', len(L.receipts()), 'chain ok')
