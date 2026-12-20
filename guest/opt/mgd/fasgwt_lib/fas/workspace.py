"""Bounded local GWT reference loop. No network/LLM/host actions. SQLite sidecar only."""
import sqlite3, json, math, time
from copy import deepcopy
from .language import canonical, digest, packet, decode, CONCEPTS
from .runtime import run, validate_state
from .eea import hyperposition, gwt_event
from .adaptive import validate, expand, learn_overlay, grounded_overlay

class Workspace:
    def __init__(self,path,*,allow=(),on=.6,off=.2,tau=3.,min_interval=1.,max_depth=3,max_events=1000):
        if not (0<=off<on<1 and tau>0 and min_interval>0 and 0<=max_depth<=16 and 1<=max_events<=100000): raise ValueError('limits')
        self.cfg={'on':on,'off':off,'tau':tau,'min_interval':min_interval,'max_depth':max_depth,'max_events':max_events,'allow':sorted(set(allow))}
        if not all(math.isfinite(x) for x in (on,off,tau,min_interval)): raise ValueError('nonfinite limits')
        self.db=sqlite3.connect(path,check_same_thread=False); self.db.execute('PRAGMA journal_mode=WAL'); self.db.execute('PRAGMA foreign_keys=ON')
        self.db.executescript('CREATE TABLE IF NOT EXISTS eea_state (id INTEGER PRIMARY KEY CHECK(id=1), payload BLOB NOT NULL); CREATE TABLE IF NOT EXISTS eea_events (id TEXT PRIMARY KEY, parent TEXT REFERENCES eea_events(id), payload BLOB NOT NULL); CREATE TABLE IF NOT EXISTS eea_manifests (pin TEXT PRIMARY KEY,payload BLOB NOT NULL);')
        initial={'cfg':self.cfg,'t':0.,'q':0.,'drive':0.,'armed':True,'last':None,'field':{},'candidate_pool':[],'state':None,'parent':None,'depth':0,'halted':False}
        with self.db: self.db.execute('INSERT OR IGNORE INTO eea_state VALUES(1,?)',(canonical(initial),))
        if self._get()['cfg']!=self.cfg: self.close(); raise ValueError('persisted configuration mismatch')
    def close(self): self.db.close()
    def _get(self): return json.loads(self.db.execute('SELECT payload FROM eea_state WHERE id=1').fetchone()[0])
    def _save(self,s): self.db.execute('UPDATE eea_state SET payload=? WHERE id=1',(canonical(s),))
    def _event(self,kind,parent,**fields):
        body={'kind':kind,'parent':parent,'authority':'none','mode':'SHADOW',**fields}; eid=digest(body)
        if self.db.execute('SELECT 1 FROM eea_events WHERE id=?',(eid,)).fetchone(): return eid
        if self.db.execute('SELECT COUNT(*) FROM eea_events').fetchone()[0]>=self.cfg['max_events']: raise RuntimeError('event capacity; transaction rolled back')
        self.db.execute('INSERT INTO eea_events VALUES(?,?,?)',(eid,parent,canonical(body))); return eid
    def receipts(self): return [dict(json.loads(b),id=i) for i,b in self.db.execute('SELECT id,payload FROM eea_events ORDER BY rowid')]
    def _advance(self,s,t):
        if not math.isfinite(t) or t<s['t']: raise ValueError('nonmonotonic logical time')
        s['q']=s['drive']+(s['q']-s['drive'])*math.exp(-(t-s['t'])/self.cfg['tau']); s['t']=t
        if s['q']<=self.cfg['off']: s['armed']=True
    def _due(self,s):
        if s['halted'] or not s['armed'] or s['parent'] is None or not s['candidate_pool'] or s['depth']>self.cfg['max_depth']: return None
        q,d=s['q'],s['drive']; on=self.cfg['on']; t=s['t']
        if q>=on-1e-12: crossing=t
        elif d<=on: return None
        else: crossing=t-self.cfg['tau']*math.log((d-on)/(d-q))
        return max(crossing,(s['last']+self.cfg['min_interval']) if s['last'] is not None else crossing)
    def next_due(self): return self._due(self._get())
    def observe(self,*,event_key,t,kind,evidence,affect,affinity,state,candidates):
        if kind not in {'AFFECT_CHANGED','MEMORY_ACTIVATED','MODEL_CONFLICT','PREDICTION_ERROR','WATCHDOG'} or not isinstance(event_key,str) or not 0<len(event_key)<=128: raise ValueError('event')
        if len(evidence)>256 or len(candidates)>64: raise ValueError('input bound')
        with self.db:
            self.db.execute('BEGIN IMMEDIATE'); s=self._get()
            if s['halted']: return None
            if self.db.execute("SELECT 1 FROM eea_events WHERE json_extract(payload,'$.event_key')=?",(event_key,)).fetchone(): return None
            if not math.isfinite(t) or t<s['t']: raise ValueError('nonmonotonic logical time')
            if kind=='WATCHDOG': return self._event('WATCHDOG_ONLY',None,event_key=event_key,t=t)
            validate_state(state); field=hyperposition(evidence,affect,affinity)
            for c in candidates:
                if set(c)!={'wire','concept'} or c['concept'] not in CONCEPTS: raise ValueError('candidate')
                decode(c['wire'])
            self._advance(s,t)
            old={r['concept']:r['probability'] for r in s['field'].get('active',[])}; new={r['concept']:r['probability'] for r in field['active']}
            shift=sum(abs(new.get(k,0)-old.get(k,0)) for k in old.keys()|new.keys())/2
            drive=min(1.,shift+abs(affect)*.65) if new else 0.
            parent=self._event('INTERNAL_EVENT',None,event_key=event_key,t=t,source=kind,field=field,drive=drive)
            s.update(field=field,drive=drive,candidate_pool=candidates,state=state,parent=parent,depth=0); self._save(s); return parent
    def step(self,t):
        """Only process a due crossing; a single transaction covers all phases and reentry."""
        with self.db:
            self.db.execute('BEGIN IMMEDIATE'); s=self._get(); due=self._due(s)
            if due is None or t+1e-9<due: return None
            self._advance(s,t)
            if s['q']+1e-9<self.cfg['on']: return None
            p=self._event('PROPOSAL',s['parent'],t=t,depth=s['depth'],q=s['q'],candidates=s['candidate_pool'])
            field={r['concept']:r['probability'] for r in s['field']['active']}; scored=[]
            for c in s['candidate_pool']:
                # Actual local capability gate and interpreter; no candidate can grant privileges.
                try: result=run(packet(c['wire']),s['state'],allow=self.cfg['allow'])
                except ValueError: continue
                change=result['state']!=s['state']; score=field.get(c['concept'],0.)*int(change)
                scored.append((score,c,result))
            scored.sort(key=lambda z:(-z[0],z[1]['wire'],z[1]['concept']))
            comp=self._event('COMPETITION',p,scores=[{'score':a,'candidate':b} for a,b,_ in scored]); s.update(q=0.,drive=0.,armed=True,last=t)
            if not scored or scored[0][0]<=0:
                selection=self._event('ABSTAIN',comp,t=t); self._save(s); return selection
            score,c,result=scored[0]; selection=self._event('SELECTION',comp,winner=c,score=score)
            broadcast=self._event('BROADCAST',selection,candidate=c,receipt=result['receipt'])
            uptake=self._event('UPTAKE',broadcast,after_sha256=digest(result['state']))
            # Reentry is driven by a verified state change, not a new external prompt.
            remaining=[v for v in s['candidate_pool'] if v['wire']!=c['wire']]
            # An identical wire may not recur in the same causal chain.
            # Uptake adds concept evidence from the interpreter, not generated self-report.
            prior=[{'concept':r['concept'],'weight':max(1,min(1000,round(100*r['probability']))),'source':'prior'} for r in s['field']['active']]
            seen_concepts=sorted({e['concept'] for e in result['receipt']['events'] if 'concept' in e})
            evidence=prior+[{'concept':k,'weight':20,'source':'uptake'} for k in seen_concepts]
            next_field=hyperposition(evidence,0.,{})
            s.update(state=result['state'],field=next_field,candidate_pool=remaining,parent=self._event('REENTRY',uptake,depth=s['depth']+1,field=next_field),depth=s['depth']+1,drive=score if remaining and s['depth']<self.cfg['max_depth'] else 0.)
            self._save(s); return broadcast
    def drain(self, *, max_steps=16, realtime=False, max_wait=60.):
        """Bounded event-driven runner. In real time wait for predicted crossing, never periodic cognition."""
        if type(max_steps) is not int or not 1<=max_steps<=64 or not math.isfinite(max_wait) or max_wait<0: raise ValueError('runner limits')
        results=[]; deadline=time.monotonic()+max_wait
        for _ in range(max_steps):
            due=self.next_due()
            if due is None: break
            if realtime:
                delay=max(0.,due-self._get()['t'])
                if time.monotonic()+delay>deadline: break
                time.sleep(delay)
            result=self.step(due)
            if result is None: break
            results.append(result)
        return results
    def halt(self):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE'); s=self._get(); s.update(halted=True,drive=0.,armed=False); self._save(s)
    def publish_semantics(self,proposal,parent_id):
        """Broadcast a reviewable observation, never activate an executable lexicon."""
        event=gwt_event(proposal,parent_id)
        if not event['eligible_for_review']: raise ValueError('candidate ineligible')
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            if self._get()['halted']: raise RuntimeError('halted')
            p=self._event('SEMANTIC_PROPOSAL',parent_id,proposal=event)
            c=self._event('SEMANTIC_COMPETITION',p,score=proposal['net_bytes'])
            b=self._event('SEMANTIC_BROADCAST',c,manifest_sha256=proposal['manifest_sha256'],requires_review=True)
            return b
    def evaluate_overlay(self,train,holdout,parent_id,*,previous=None,previous_pin=None):
        """Recompute held-out compression and 2x2 interventions, publish only eligible observations."""
        p=grounded_overlay(train,holdout,allow=self.cfg['allow'],previous=previous,previous_pin=previous_pin)
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            if self._get()['halted']: raise RuntimeError('halted')
            e=self._event('OVERLAY_PROPOSAL',parent_id,proposal=p)
            c=self._event('OVERLAY_COMPETITION',e,incremental_bytes=p['holdout_incremental_savings'])
            if p['eligible_for_review']:
                b=self._event('OVERLAY_BROADCAST',c,manifest_sha256=p['manifest_sha256'],requires_review=True)
            else: b=self._event('OVERLAY_ABSTAIN',c)
        return p,b
    def register_overlay(self,manifest,pin):
        """Explicit local caller supplies expected pin; no automatic promotion. Store only."""
        validate(manifest,pin)
        with self.db: self.db.execute('INSERT OR IGNORE INTO eea_manifests VALUES(?,?)',(pin,canonical(manifest)))
    def decode_overlay(self,frame,*,trusted_pin):
        row=self.db.execute('SELECT payload FROM eea_manifests WHERE pin=?',(trusted_pin,)).fetchone()
        if row is None: raise ValueError('unknown local pin')
        return expand(frame,json.loads(row[0]),trusted_pin)
