from common import *
import fas.eca as e
s = demo_state('pass')
e.ECA(s, POOL, allow=ALLOW, variant='D')  # defaults must construct
e.W_FIELD.update({('memory', 'conflict'): .9, ('conflict', 'memory'): .9})
try: e.ECA(s, POOL, allow=ALLOW, variant='D'); raise SystemExit('FAIL: non-contractive field accepted')
except ValueError: pass
print('C2 contraction guard works')
