import json, os, sqlite3, sys, tempfile
sys.path.insert(0, __file__.rsplit('/tests/', 1)[0])
import initiative as I

T0 = 1_800_000_000.
row = lambda i, reife, rang, text='learn x': {'wunsch_id': i, 'text': text, 'reife': reife, 'rang': rang, 'passung': 0.5, 'kontexte': 2}
L = {'liste': [row('w1', 0.8, 0.7), row('w2', 0.3, 0.9), row('w3', 0.9, 0.2), row('w4', 0.6, 0.6)]}

# 1) only wishes that are ripe on BOTH measures are raised: w1 and w4, strongest first
acts, s = I.decide_wishes(I.fresh_state(), L, T0)
assert [a[1] for a in acts] == ['w1', 'w4'], acts
# 2) the same wishes are not raised again for a day, then they are
acts2, s = I.decide_wishes(s, L, T0 + 3600)
assert acts2 == [], acts2
acts3, s = I.decide_wishes(s, L, T0 + 90000)
assert [a[1] for a in acts3] == ['w1', 'w4'], acts3
# 3) daily cap: ten ripe wishes raise at most WISH_PER_DAY
many = {'liste': [row(f'x{i}', 0.9, 0.9) for i in range(10)]}
acts, _ = I.decide_wishes(I.fresh_state(), many, T0)
assert len(acts) == I.WISH_PER_DAY, len(acts)
# 4) missing, broken or odd lists are silence, never an exception
for bad in (None, {}, {'liste': 'x'}, {'liste': [1, None, {'wunsch_id': 'a', 'reife': 'oops', 'rang': 1}]}, []):
    a, _ = I.decide_wishes(I.fresh_state(), bad, T0)
    assert a == [], (bad, a)
# 5) old state files without the wish keys still load
st = I.load_state({'verdict': None, 'failing': [], 'day': None, 'diag': 0, 'reflect': 0})
assert st['wishes'] == {}
# 6) end to end through step(): a row of kind 'wish' lands in the table, a stable organ stays quiet otherwise
with tempfile.TemporaryDirectory() as d:
    db = os.path.join(d, 'u.db'); calls = []
    status = {'eca': {'verdict': 'STABLE', 'n': 1}, 'world': {'on': True, 'status': 'ok', 'failing': []}}
    ask = lambda p: calls.append(p) or 'I would like to try it; I need a lens; ask the user for a mirror.'
    s = I.step(I.fresh_state(), status, T0, db=db, kill=os.path.join(d, 'nokill'), ask=ask,
               reflect=lambda v: 'r', wishes=L)
    kinds = [r[0] for r in sqlite3.connect(db).execute('select kind from mg_initiative order by id')]
    assert kinds.count('wish') == 2 and 'diagnose' not in kinds, kinds
    assert len(calls) == 2 and 'ripened' in calls[0]
    # kill file stops it all
    open(os.path.join(d, 'kill'), 'w').close()
    n0 = len(calls)
    I.step(I.fresh_state(), status, T0 + 99999, db=db, kill=os.path.join(d, 'kill'), ask=ask, reflect=lambda v: 'r', wishes=L)
    assert len(calls) == n0
# 7) a secret inside a wish text is redacted before it reaches the model
with tempfile.TemporaryDirectory() as d:
    seen = []
    I.step(I.fresh_state(), {'eca': {'verdict': 'STABLE', 'n': 1}, 'world': {'on': True, 'status': 'ok', 'failing': []}},
           T0, db=os.path.join(d, 'u.db'), kill=os.path.join(d, 'nokill'), ask=lambda p: seen.append(p) or 'ok',
           reflect=lambda v: 'r', wishes={'liste': [row('w9', 0.9, 0.9, 'use token=abc123secret for it')]})
    assert 'abc123secret' not in seen[0], seen[0]
print('c19 ok')
