from common import *
import random
from fas.eca import ECA
bad, ends = 0, {}
for seed in range(200):
    g = random.Random(seed); st = demo_state(g.choice(['fail', 'pass', 'unknown']))
    m = ECA(st, POOL, allow=ALLOW, variant='D'); m.observe({c: g.random() * .6 for c in g.sample(['conflict', 'memory', 'hypothesis', 'failure', 'novelty'], 3)}, P=g.random() * .5)
    v = m.settle(64); ends[v] = ends.get(v, 0) + 1; bad += v in ('LIMIT', 'CYCLE', 'RUNNING')
assert bad == 0, ends
print('C7 200 seeded episodes all terminal, no cycle/limit:', ends)
