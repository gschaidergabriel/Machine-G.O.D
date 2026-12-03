import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from fas import assemble, demo_state
SRC = {'recovery': 'IF FAILED RESTORE ELSE SKIP END', 'failure': 'IF FAILED RECORD_FAILURE ELSE SKIP END',
       'memory': 'IF FAILED REMEMBER @failure ELSE SKIP END', 'uncertain': 'SAY @uncertain'}
POOL = [{'wire': assemble(s), 'concept': c} for c, s in SRC.items()]
ALLOW = ('checkpoint.restore', 'memory.write', 'message.emit')
TERMINAL = {'STABLE', 'STALLED', 'BUDGET_EXHAUSTED'}
