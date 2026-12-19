from common import *
import os, sqlite3, subprocess, sys, tempfile
from fas.eca import ECA, verify_chain
from fas.eca_store import ECAStore
d = tempfile.mkdtemp(); p = d + '/eca.sqlite'
m = ECA(demo_state('fail'), POOL, allow=ALLOW, variant='D'); m.observe({'conflict': .6, 'failure': .4})
for _ in range(120): m.evaluate()  # long run: memory must stay bounded
assert len(m.receipts) <= 256 and len(m.seen) <= 4096 and verify_chain(m.receipts)
ECAStore(p).save(m)
code = "import sys; sys.path.insert(0,'tests'); from common import *; from fas.eca_store import ECAStore; import json; m=ECAStore(sys.argv[1]).load(POOL, allow=ALLOW); print(json.dumps([m.n, m.f, m.F]))"
out = subprocess.run([sys.executable, '-c', code, p], capture_output=True, text=True, check=True).stdout
import json; assert json.loads(out) == [m.n, m.f, m.F], 'not preserved across process restart'
r = ECAStore(p).load(POOL, allow=ALLOW); a, b = m.evaluate(), r.evaluate(); assert a['receipt_sha256'] == b['receipt_sha256']
db = sqlite3.connect(p); db.execute("UPDATE eca_state SET payload = substr(payload, 1, 40)"); db.commit()
assert ECAStore(p).load(POOL, allow=ALLOW) is None, 'corrupt state must load as None, not crash'
print('C9 store: bounded, survives restart, corruption handled')
