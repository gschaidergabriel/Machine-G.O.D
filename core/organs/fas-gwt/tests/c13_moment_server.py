import os, sys, tempfile
d = tempfile.mkdtemp(); os.environ['MG_FASGWT_DB'] = d + '/w.sqlite'; os.environ['MG_FASGWT_ECA_DB'] = d + '/e.sqlite'
sys.path.insert(0, __file__.rsplit('/tests/', 1)[0])
import server
def drive(o, key):
    o.observe({'event_key': key, 'frame': {'winner': 'G5', 'max_score': .9, 'thresh': .3, 'step': 1}})
    for _ in range(80):
        o._last_eca_eval = 0; o.tick()
        if o.eca_verdict() != 'RUNNING': break
o = server.Organ(); drive(o, 'a'); L = o.moments_list(); assert len(L) == 1 and L[0]['verdict'] in ('STABLE', 'STALLED'), L
for _ in range(5): o._last_eca_eval = 0; o.tick()
assert len(o.moments_list()) == 1, 'terminal state must not re-capture'
drive(o, 'b'); assert len(o.moments_list()) == 2
mid = o.moments_list()[0]['id']; m = o.moment(mid); assert m and m['report'] and m['mode'] == 'SHADOW'
o.ws.close(); o2 = server.Organ(); assert len(o2.moments_list()) == 2, 'moments lost on restart'
print('C13 server captures one sealed moment per terminal transition, survives restart')
