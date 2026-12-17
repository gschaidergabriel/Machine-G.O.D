from common import *
from fas.eca import ECA, verify_chain


def drive(v, steps=300, total=400):
    m = ECA(demo_state('fail'), POOL, allow=('memory.write',), variant=v, total_steps=total)
    fires = []
    for i in range(steps):
        m.observe({'conflict': .6, 'failure': .4})
        r = m.evaluate()
        if r['fired']:
            fires.append((i, r['cause'], r['winner']))
    return m, fires


# 1. baseline D deadlocks after the first abstain although the pressure persists (A stays above on)
d, fd = drive('D')
assert fd[-1][2] is None and not d.armed and len(fd) == 3, fd
assert d.receipts[-1]['A'] >= d.cfg['on'], 'scenario must keep the pressure up'

# 2. R retries with delay min(64, 4*2^n): gaps 4, 8, 16, 32, 64, 64 ...
r, fr = drive('R')
retries = [i for i, c, w in fr if c == 'retry']
assert fr[:3] == fd, 'R must behave like D until the first abstain'
assert all(w is None for i, c, w in fr[2:]), 'scenario must stay unresolved'
gaps = [b - a for a, b in zip([fr[2][0]] + retries, retries)]
assert gaps[:5] == [4, 8, 16, 32, 64] and set(gaps[5:]) <= {64}, gaps
assert not r.armed, 'an abstain never re-arms; only a productive fire or A<=off does'
assert verify_chain(r.receipts), 'hash chain'

# 3. limits still bind: no retry once the step budget is gone
b, fb = drive('R', steps=300, total=6)
assert sum(1 for f in fb if f[0] > 6) == 0, fb

# 4. restart persistence: snapshot mid-incident, restore, the schedule continues identically
m, _ = drive('R', steps=20)
due = m.retry['due']
assert due is not None and m.retry['n'] >= 1, m.retry
m2 = ECA.restore(m.snapshot(), POOL, allow=('memory.write',))
assert m2.retry == m.retry
for k in (m, m2):
    while k.n <= due:
        k.observe({'conflict': .6, 'failure': .4}); k.evaluate()
assert m.receipts[-1]['cause'] == m2.receipts[-1]['cause'] == 'retry'
assert m.receipts[-1]['receipt_sha256'] == m2.receipts[-1]['receipt_sha256']

# 5. recovery clears the incident: pressure falls on its own (A<=off) -> cursor reset, re-armed
q = ECA(demo_state('fail'), POOL, allow=ALLOW, variant='R')
q.observe({'conflict': .6, 'failure': .4})
assert q.settle(64) == 'STABLE'  # repaired: the pressure falls
q.retry = {'n': 3, 'due': q.n + 1000}
for _ in range(32):
    q.evaluate()
assert q.receipts[-1]['A'] <= q.cfg['off'], q.receipts[-1]['A']
assert q.retry == {'n': 0, 'due': None} and q.armed

# 6. receipts of D carry no retry key (policy isolation)
assert all('retry' not in x for x in d.receipts) and all('retry' in x for x in r.receipts)
print('C18 incident backoff: D deadlock after 3 fires, R retries', len(retries), 'gaps', gaps[:6])
