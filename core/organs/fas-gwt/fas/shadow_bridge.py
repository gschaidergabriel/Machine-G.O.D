"""Local reference bridge. Emits observations only; no model, tool or host calls."""
import sqlite3
from math import isfinite
from .language import canonical, digest
from .eea import hyperposition, gwt_event

class ShadowBridge:
    def __init__(self, path, *, on=0.5, off=0.2, min_interval=5., max_depth=3, max_events=1000):
        if not (0 <= off < on <= 2 and min_interval >= 0 and max_depth >= 0 and max_events > 0):
            raise ValueError('invalid limits')
        self.on, self.off, self.interval, self.depth, self.limit = on, off, min_interval, max_depth, max_events
        self.db = sqlite3.connect(path)
        self.db.execute('CREATE TABLE IF NOT EXISTS shadow_receipts (id TEXT PRIMARY KEY, payload BLOB NOT NULL)')
        self.db.commit()
        self.last = None
        self.last_t = None
        self.last_ignition = None
        self.armed = True
        self.count = self.db.execute('SELECT COUNT(*) FROM shadow_receipts').fetchone()[0]

    def close(self): self.db.close()

    def observe(self, *, event_id, kind, t, evidence, affect, affinity, depth=0):
        if kind not in {'AFFECT_CHANGED','MEMORY_ACTIVATED','MODEL_CONFLICT','PREDICTION_ERROR','WORKSPACE_REENTRY','WATCHDOG'}:
            raise ValueError('unknown event')
        if not isinstance(event_id,str) or not event_id or len(event_id)>128 or not isfinite(t) or t<0 or type(depth) is not int or depth<0:
            raise ValueError('invalid event')
        if self.last_t is not None and t < self.last_t: raise ValueError('nonmonotonic time')
        if self.count >= self.limit: return {'decision':'CAPACITY','authority':'none'}
        if self.db.execute('SELECT 1 FROM shadow_receipts WHERE id=?',(event_id,)).fetchone():
            return {'decision':'DUPLICATE','authority':'none'}
        field = hyperposition(evidence, affect, affinity)
        p = {r['concept']:r['probability'] for r in field['active']}
        # L1 change in concept probability plus affect displacement, relative to previous observation.
        pressure = 0. if self.last is None else min(2., sum(abs(p.get(k,0)-self.last[0].get(k,0)) for k in p.keys()|self.last[0].keys()) + abs(affect-self.last[1]))
        decision='ABSTAIN'; armed=self.armed; ignition=self.last_ignition
        if kind=='WATCHDOG': decision='WATCHDOG_ONLY'
        elif depth>self.depth: decision='DEPTH_LIMIT'
        else:
            if pressure <= self.off: armed=True
            if armed and pressure>=self.on and (ignition is None or t-ignition>=self.interval):
                decision='SHADOW_PROPOSAL'; armed=False; ignition=t
        body={'schema':'fas.eea.state-receipt/1','event_id':event_id,'kind':kind,'t':t,'depth':depth,'pressure':pressure,'field':field,'decision':decision,'mode':'SHADOW','authority':'none'}
        if decision=='SHADOW_PROPOSAL':
            body['proposal']={'type':'ENDOGENOUS_STATE_PROPOSAL','phase':'PROPOSAL','parent_id':event_id,'mode':'SHADOW','authority':'none','requires_review':True}
        receipt=dict(body,receipt_id=digest(body))
        with self.db: self.db.execute('INSERT INTO shadow_receipts VALUES (?,?)',(event_id,canonical(receipt)))
        self.count+=1; self.last_t=t
        if kind!='WATCHDOG' and depth<=self.depth:
            self.last=(p,affect); self.armed=armed; self.last_ignition=ignition
        return receipt

    def semantic_event(self, proposal, parent_id):
        """Validate existing v0.2 content-addressed candidate; no automatic promotion."""
        return gwt_event(proposal,parent_id)
