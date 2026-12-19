import os, sys, tempfile, json
d = tempfile.mkdtemp(); os.environ['MG_FASGWT_DB'] = d + '/ws.sqlite'; os.environ['MG_FASGWT_ECA_DB'] = d + '/eca.sqlite'
sys.path.insert(0, __file__.rsplit('/tests/', 1)[0])
import server
o = server.Organ()
for i in range(4): o.observe({'event_key': 'k%d' % i, 'frame': {'winner': 'G5', 'max_score': .9, 'thresh': .3, 'step': i}}); o.tick()
s = o.status()['eca']
assert s['mode'] == 'SHADOW' and s['authority'] == 'none' and s['n'] >= 4 and 'verdict' in s, s
n, f = o.eca.n, list(o.eca.f); o.ws.close()
o2 = server.Organ(); assert o2.eca.n >= n and o2.eca.allow == frozenset({'memory.write'}), 'ECA not restored or capability widened'
o2.ws.close(); os.environ['MG_FASGWT_ECA_OFF'] = '1'; o3 = server.Organ(); assert o3.status()['eca'] == {'mode': 'off'}; o3.ws.close()
print('C10 server wires ECA: status, restart, kill switch')
