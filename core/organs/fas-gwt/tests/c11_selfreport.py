import os, sys, tempfile, copy
d = tempfile.mkdtemp(); os.environ['MG_FASGWT_DB'] = d + '/w.sqlite'; os.environ['MG_FASGWT_ECA_DB'] = d + '/e.sqlite'
sys.path.insert(0, __file__.rsplit('/tests/', 1)[0])
import server
from fas.selfmodel import verify
o = server.Organ(); o.observe({'event_key': 'k', 'frame': {'winner': 'G5', 'max_score': .9, 'thresh': .3, 'step': 1}})
rep = o.self_report(); by = {c['id']: c for c in rep}
assert {c['status'] for c in rep} <= {'OBSERVED', 'UNKNOWN', 'UNMEASURABLE'}
assert all(c['status'] != 'OBSERVED' or (c.get('probe') and 'value' in c) for c in rep), 'OBSERVED claim without probe'
assert by['synthetic_state']['status'] == 'OBSERVED' and by['synthetic_state']['value'] is True
assert by['authority']['value'] == 'none' and by['allow']['value'] == ['memory.write']
assert by['host_reads_eca']['status'] == 'UNKNOWN' and by['consciousness']['status'] == 'UNMEASURABLE'
assert verify(rep, o) == [], 'fresh report must verify against live state'
bad = copy.deepcopy(rep); [c.update(value='forged') for c in bad if c['id'] == 'authority']
assert [c['id'] for c in verify(bad, o)] == ['authority'], 'forged claim not caught'
o.eca.state['test']['status'] = 'pass'; o.eca.state['test']['id'] = 'real-1'
assert verify(rep, o), 'stale claim (state changed) must be flagged'
print('C11 self-report: every claim probed, unknowns named, forgery and staleness caught')
