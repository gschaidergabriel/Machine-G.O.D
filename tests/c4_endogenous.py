from common import *
from fas.eca import ECA
m = ECA(demo_state('fail'), POOL, allow=ALLOW, variant='D'); m.observe({'conflict': .6, 'failure': .4})
rec = [m.evaluate()]; v = m.settle(64); rec += m.receipts[1:]
fired = [r for r in m.receipts if r['fired']]
assert any(r['cause'] != 'reactive' for r in fired), 'no impulse without new external input'
assert sum(r['cause'] == 'endogenous' for r in m.receipts[1:]) > 0, 'no evaluation was endogenous'
assert v == 'STABLE', v
from fas.eca import unresolved
assert unresolved(m.state) == 0, m.state
print('C4 endogenous repair chain, verdict', v, 'fires', len(fired))
