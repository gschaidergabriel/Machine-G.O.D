from common import *
from fas.eca import ECA
m = ECA(demo_state('fail'), POOL, allow=(), variant='D'); m.observe({'conflict': 1., 'failure': 1.})
before = m.state; m.evaluate(); m.settle(40)
assert m.state == before, 'state changed without any granted capability'
assert all(r['allow'] == [] and r['authority'] == 'none' for r in m.receipts)
try: ECA(demo_state('fail'), [dict(POOL[0], allow=['memory.write'])], variant='D'); raise SystemExit('FAIL: candidate carrying allow accepted')
except ValueError: pass
print('C5 impulses grant nothing')
