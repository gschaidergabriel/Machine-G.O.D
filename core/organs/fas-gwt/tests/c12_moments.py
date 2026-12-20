from common import *
import copy, sqlite3, tempfile
from fas.eca import ECA, verify_chain
from fas.moments import capture, seal_ok, replay, MomentStore
m = ECA(demo_state('fail'), POOL, allow=ALLOW, variant='D'); m.observe({'conflict': .6, 'failure': .4}); m.evaluate(); assert m.settle(64) == 'STABLE'
mom = capture(m, [{'id': 'authority', 'status': 'OBSERVED', 'probe': 'authority', 'value': 'none'}])
assert mom['schema'] == 'fas.moment/1' and mom['mode'] == 'SHADOW' and seal_ok(mom)
assert mom['observables']['verdict'] == 'STABLE' and len(mom['receipts_window']) <= 16 and verify_chain(mom['receipts_window'])
assert sum(mom['observables']['cause_counts'].values()) == len(mom['receipts_window'])
bad = copy.deepcopy(mom); bad['observables']['A'] += .01; assert not seal_ok(bad), 'tamper undetected'
a, b = replay(mom, POOL, allow=ALLOW), replay(mom, POOL, allow=ALLOW)
assert a['receipt_sha256'] == b['receipt_sha256'] and a['parent'] == mom['receipts_window'][-1]['receipt_sha256'], 'replay not deterministic or not continuing'
p = tempfile.mkdtemp() + '/mo.sqlite'; st = MomentStore(p); i = st.add(mom); assert st.add(mom) == i and len(st.list()) == 1, 'not idempotent'
assert st.get(i)['sha256'] == mom['sha256']
db = sqlite3.connect(p); db.execute("UPDATE eca_moments SET payload=replace(payload,'STABLE','STALLED')"); db.commit()
assert st.get(i) is None, 'tampered row must not load'
for k in range(250): st2 = MomentStore(tempfile.mkdtemp() + '/x.sqlite') if k == 0 else st2; x = copy.deepcopy(mom); x['observables']['n_probe'] = k; x.pop('sha256'); st2.add(__import__('fas.moments', fromlist=['seal']).seal(x))
assert len(st2.list()) <= 200, 'ring cap'
print('C12 moments: sealed, replayable, tamper-evident, bounded')
