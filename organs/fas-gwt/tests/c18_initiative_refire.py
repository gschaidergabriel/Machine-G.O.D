import sys
sys.path.insert(0, __file__.rsplit('/tests/', 1)[0])
import initiative as I

T0 = 1_800_000_000.
st = lambda v, f, s='fail': {'eca': {'verdict': v, 'n': 10}, 'world': {'on': True, 'status': s, 'failing': f}}
A = ['units_failed:a.service', 'units_failed:b.service']


def replay(status, hours=24, step=60):
    s = I.fresh_state(); fires = []
    for k in range(hours * 3600 // step):
        acts, s = I.decide(s, status, T0 + k * step)
        if acts:
            fires.append((k * step, acts))
    return fires


# 1) baseline of the old logic: 1 fire in 24 h on a persistent failure. New: bounded, backed-off re-fires.
f = replay(st('STALLED', A))
t = [x[0] for x in f]
assert t[0] == 0 and len(f) >= 6, t
gaps = [b - a for a, b in zip(t, t[1:])]
assert gaps[0] == I.REFIRE_BASE_S and all(g >= I.REFIRE_BASE_S for g in gaps), gaps
assert gaps[1] == 2 * I.REFIRE_BASE_S and max(gaps) <= I.REFIRE_CAP_S, gaps
# 2) caps respected: diagnose <= 6/day, reflect <= 12/day
nd = sum(a[0] == 'diagnose' for _, acts in f for a in acts)
nr = sum(a[0] == 'reflect' for _, acts in f for a in acts)
for day in {int((T0 + x) // 86400) for x in t}:  # the caps are per UTC day, the replay may span two
    day_acts = [a for x, acts in f if int((T0 + x) // 86400) == day for a in acts]
    assert sum(a[0] == 'diagnose' for a in day_acts) <= I.DIAG_PER_DAY, day
    assert sum(a[0] == 'reflect' for a in day_acts) <= I.REFLECT_PER_DAY, day
# a flood of 40 failing checks: the daily diagnose cap really bites
flood = [f'units_failed:u{i}.service' for i in range(40)]
ff = replay(st('STALLED', flood), hours=12)  # 12 h from 08:00 UTC stays inside one UTC day
assert 0 < sum(a[0] == 'diagnose' for _, acts in ff for a in acts) <= I.DIAG_PER_DAY
# 3) re-fires rotate through the failing checks
d = [a[1] for _, acts in f[1:] for a in acts if a[0] == 'diagnose']
assert set(d[:2]) == set(A), d
# 4) healthy and STABLE: silent forever; RUNNING never triggers
assert replay(st('STABLE', [], 'pass')) == [replay(st('STABLE', [], 'pass'))[0]]
assert replay(st('RUNNING', A)) == []
# 5) STALLED without failing checks still gets reflections (not diagnoses)
f2 = replay(st('STALLED', [], 'pass'))
assert len(f2) >= 6 and all(a[0] == 'reflect' for _, acts in f2 for a in acts)
# 6) a change resets the backoff; old state files load with defaults
s = I.fresh_state(); acts, s = I.decide(s, st('STALLED', A), T0)
acts, s = I.decide(s, st('STALLED', A), T0 + I.REFIRE_BASE_S)
assert s['refires'] == 1
acts, s = I.decide(s, st('STALLED', A[:1]), T0 + I.REFIRE_BASE_S + 1)
assert s['refires'] == 0 and ('resolved', A[1]) in acts
old = {'verdict': 'STALLED', 'failing': [], 'day': 1, 'diag': 0, 'reflect': 0}
assert I.load_state(old)['next_at'] is None and I.load_state('x') == I.fresh_state()
# 7) a kill file mid-run still wins (step returns state unchanged)
import os, tempfile
k = tempfile.mkdtemp() + '/OFF'; open(k, 'w').close()
s0 = I.fresh_state()
assert I.step(s0, st('STALLED', A), T0, kill=k, ask=None, reflect=None) is s0
print('c18 ok: 24h persistent failure ->', len(f), 'fires (old logic: 1),', nd, 'diagnoses,', nr, 'reflections, at min', [x // 60 for x in t])
