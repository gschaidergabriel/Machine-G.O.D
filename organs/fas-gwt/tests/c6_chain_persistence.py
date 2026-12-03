from common import *
import copy
from fas.eca import ECA, verify_chain
m = ECA(demo_state('fail'), POOL, allow=ALLOW, variant='D'); m.observe({'conflict': .6, 'failure': .4}); m.evaluate(); m.evaluate()
assert verify_chain(m.receipts)
snap = copy.deepcopy(m.snapshot()); import json; snap = json.loads(json.dumps(snap))  # must be JSON-clean
r = ECA.restore(snap, POOL, allow=ALLOW)
assert r.f == m.f and r.state == m.state and r.F == m.F and r.steps_left == m.steps_left, 'field not preserved'
a, b = m.evaluate(), r.evaluate()
assert a['receipt_sha256'] == b['receipt_sha256'], 'restored run diverges'
assert verify_chain(r.receipts) and r.receipts[-1]['parent'] == m.receipts[-2]['receipt_sha256']
bad = copy.deepcopy(r.receipts); bad[1]['A'] += .1
assert not verify_chain(bad), 'tampering not detected'
print('C6 chain verified, persistence round-trips')
