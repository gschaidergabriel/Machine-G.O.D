"""Shadow-only EEA extension for original FAS3/1. No runtime permissions granted."""
from collections import Counter, defaultdict
from math import log2, exp, isfinite
from .language import BOOK_HASH, CONCEPTS, OPS, WORDS, decode, digest, canonical, packet, FASError
from .lexicon import learn, validate, shorten, expand, RESERVED, SCHEMA
from .runtime import replay
from .context import activation

class Tokenizer:
    """Native triplet vocabulary, stable IDs; not a pretrained LLM tokenizer."""
    def encode(self, wire):
        decode(wire)
        return [WORDS.index(wire[i:i+3]) for i in range(0,len(wire),3)]
    def decode(self, ids):
        if any(type(i) is not int or not 0<=i<len(WORDS) for i in ids): raise FASError('invalid token ID')
        wire=''.join(WORDS[i] for i in ids)
        decode(wire)
        return wire

def entropy(xs):
    c=Counter(xs); n=sum(c.values())
    return -sum(v/n*log2(v/n) for v in c.values()) if n else 0.0

def pid_min(rows):
    """Discrete Williams-Beer I_min plug-in estimator; small samples biased."""
    rows=list(rows)
    if not rows: raise ValueError('empty sample')
    a,b,y=zip(*rows); n=len(rows)
    def mi(x,z): return entropy(x)+entropy(z)-entropy(list(zip(x,z)))
    def specific(x,t):
        cx,cy,joint=Counter(x),Counter(y),Counter(zip(x,y))
        return sum(k/cy[t]*log2((k/cy[t])/(cx[v]/n)) for (v,z),k in joint.items() if z==t)
    r=sum(k/n*min(specific(a,t),specific(b,t)) for t,k in Counter(y).items())
    i,j,total=mi(a,y),mi(b,y),mi(list(zip(a,b)),y)
    return dict(redundancy=r,unique_a=i-r,unique_b=j-r,synergy=total-i-j+r,n=n,estimator='I_min plug-in')

def hyperposition(evidence, affect, affinity):
    """Preserve original concept/source provenance, modulate only weights."""
    if not isfinite(affect) or not -1<=affect<=1: raise ValueError('affect range')
    if any(k not in CONCEPTS or not isfinite(v) or abs(v)>4 for k,v in affinity.items()): raise ValueError('affinity')
    base=activation(evidence); rows=base['active']
    if not rows: return {'active':[], 'entropy_bits':0., 'normalized_entropy':0.}
    scores=[log2(r['weight'])*0.6931471805599453+affect*affinity.get(r['concept'],0) for r in rows]
    p=[exp(s-max(scores)) for s in scores]; total=sum(p); p=[v/total for v in p]
    h=-sum(v*log2(v) for v in p if v)
    return {'active':[dict(r,probability=v) for r,v in zip(rows,p)],'entropy_bits':h,'normalized_entropy':h/log2(len(CONCEPTS))}

def mixed_interaction(f, delta=.01):
    if not isfinite(delta) or not 0<delta<=1: raise ValueError('delta')
    vals=[f(delta,delta),f(delta,0),f(0,delta),f(0,0)]
    if not all(isfinite(v) for v in vals): raise ValueError('nonfinite transition')
    return (vals[0]-vals[1]-vals[2]+vals[3])/delta**2

def propose(episodes, *, allow=(), field, transitions, pid_rows, previous=None, previous_pin=None, min_support=2):
    """Replay-verified native full-program aliases. Transition callbacks are trusted local research code.
    PID rows are diagnostic, not proof; no automatic promotion or execution.
    """
    episodes=list(episodes)
    if len(episodes)>10000: raise ValueError('episode limit')
    learned=learn(episodes,allow=allow,min_support=min_support)
    old={} if previous is None else dict(validate(previous,previous_pin))
    entries=dict(old); free=[w for w in RESERVED if w not in entries]; candidates=[]
    for word,body in learned['manifest']['entries'].items():
        if body in entries.values() or not free or body not in transitions: continue
        interaction=mixed_interaction(transitions[body])
        if abs(interaction)<1e-8: continue
        alias=free.pop(0); entries[alias]=body
        candidates.append({'word':alias,'wire':body,'support':learned['distinct_events_per_word'][word],'grf_interaction':interaction,'ast_sha256':packet(body)['ast_sha256']})
    manifest={'schema':SCHEMA,'book_sha256':BOOK_HASH,'entries':entries}; pin=digest(manifest); validate(manifest,pin)
    # Count actual canonical frame bytes plus full proposed manifest; compare all replayed episodes.
    baseline=sum(len(canonical(m)) for m,_,_ in episodes)
    encoded=sum(len(canonical(shorten(m['wire'],manifest,expected_hash=pin))) for m,_,_ in episodes)
    overhead=len(canonical(manifest)); gain=baseline-encoded-overhead
    payload={'schema':'fas.eea.shadow/1','mode':'SHADOW','book_sha256':BOOK_HASH,'previous_pin':previous_pin,'manifest':manifest,'manifest_sha256':pin,'candidates':candidates,'field':field,'pid':pid_min(pid_rows),'wire_entropy_bits':entropy(''.join(m['wire'] for m,_,_ in episodes)),'baseline_packet_bytes':baseline,'candidate_packet_bytes':encoded,'manifest_bytes':overhead,'net_bytes':gain,'eligible_for_review':bool(candidates and gain>0),'authority':'none'}
    return dict(payload,candidate_id=digest(payload))

def gwt_event(proposal,parent_id):
    if not isinstance(parent_id,str) or not parent_id or proposal.get('mode')!='SHADOW' or proposal.get('authority')!='none': raise ValueError('invalid shadow proposal')
    body=dict(proposal); key=body.pop('candidate_id')
    if digest(body)!=key: raise ValueError('proposal hash mismatch')
    event={'type':'SEMANTIC_PROPOSAL','phase':'PROPOSAL','mode':'SHADOW','parent_id':parent_id,'candidate_id':key,'manifest_sha256':proposal['manifest_sha256'],'eligible_for_review':proposal['eligible_for_review'],'authority':'none','requires_review':True}
    return dict(event,event_id=digest(event))
