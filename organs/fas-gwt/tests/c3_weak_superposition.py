from common import *
from fas.eca import ECA
def fires(variant, ev):
    m = ECA(demo_state('pass'), POOL, allow=ALLOW, variant=variant); m.observe(ev)
    return any(m.evaluate()['fired'] for _ in range(30))
TRIO = ('memory', 'conflict', 'hypothesis')
def thr(variant, concepts):  # smallest amplitude (step .05) at which the input fires
    for k in range(1, 21):
        if fires(variant, {c: k / 20 for c in concepts}): return k / 20
    return 9
a = thr('D', TRIO); singles = min(thr('D', [c]) for c in TRIO)
assert a < 9, 'combination never fires'
assert singles > a, ('no superposition effect', a, singles)
print('C3 weak signals combine: trio fires at', a, 'single needs', singles)
