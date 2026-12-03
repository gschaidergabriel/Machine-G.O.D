"""Learned compositional FAS overlay. Original grammar/compiler remain authoritative."""
from collections import Counter
from .language import BOOK_HASH, WORDS, MAX_WORDS, canonical, digest, decode, packet, FASError
from .runtime import run
from .eea import pid_min, entropy
from copy import deepcopy

SCHEMA='fas.adaptive/1'

def validate(manifest, pin):
    if type(manifest) is not dict or set(manifest)!={'schema','book_sha256','rules'} or manifest['schema']!=SCHEMA or manifest['book_sha256']!=BOOK_HASH or digest(manifest)!=pin:
        raise FASError('invalid adaptive manifest or pin')
    rules=manifest['rules']
    if type(rules) is not list or len(rules)>128 or any(type(w) is not str for w in rules) or len(set(rules))!=len(rules): raise FASError('invalid rules')
    for w in rules:
        if not 2<=len(w)//3<=32: raise FASError('rule length')
        decode(w)
    return rules

def encode(wire, manifest, pin):
    decode(wire); rules=validate(manifest,pin)
    # Longest match, deterministic tie break; match only aligned triplets.
    choices=sorted(enumerate(rules,27),key=lambda pair:(-len(pair[1]),pair[0]))
    ids=[]; i=0
    while i<len(wire):
        match=next(((idx,w) for idx,w in choices if wire.startswith(w,i)),None)
        if match: ids.append(match[0]); i+=len(match[1])
        else: ids.append(WORDS.index(wire[i:i+3])); i+=3
    return {'schema':'fas.adaptive.frame/1','pin':pin,'ids':ids,'ast_sha256':packet(wire)['ast_sha256']}

def expand(frame, manifest, pin):
    rules=validate(manifest,pin)
    if type(frame) is not dict or set(frame)!={'schema','pin','ids','ast_sha256'} or frame['schema']!='fas.adaptive.frame/1' or frame['pin']!=pin: raise FASError('invalid frame')
    ids=frame['ids']; vocab=list(WORDS)+rules
    if type(ids) is not list or not 1<=len(ids)<=MAX_WORDS or any(type(i) is not int or not 0<=i<len(vocab) for i in ids): raise FASError('invalid ids')
    if sum(len(vocab[i]) for i in ids)>3*MAX_WORDS: raise FASError('expansion budget')
    result=packet(''.join(vocab[i] for i in ids))
    if result['ast_sha256']!=frame['ast_sha256']: raise FASError('AST mismatch')
    return result

def manifest_of(rules): return {'schema':SCHEMA,'book_sha256':BOOK_HASH,'rules':list(rules)}

def report(wires, manifest):
    pin=digest(manifest); baseline=manifest_of([]); bp=digest(baseline)
    raw=sum(len(canonical(packet(w))) for w in wires)
    base=sum(len(canonical(encode(w,baseline,bp))) for w in wires)+len(canonical(baseline))
    frames=[encode(w,manifest,pin) for w in wires]
    for w,f in zip(wires,frames):
        if expand(f,manifest,pin)!=packet(w): raise AssertionError('round trip')
    n=sum(len(f['ids']) for f in frames)
    size=sum(len(canonical(f)) for f in frames)+len(canonical(manifest))
    return {'programs':len(wires),'native_triplets':sum(len(w)//3 for w in wires),'adaptive_tokens':n,'token_entropy_bits':entropy(i for f in frames for i in f['ids']),'original_packet_bytes':raw,'unmerged_frame_bytes_with_manifest':base,'adaptive_frame_bytes_with_manifest':size,'net_overlay_savings':base-size,'net_original_savings':raw-size}

def learn_overlay(train, holdout, *, max_rules=16, min_support=3, previous=None, previous_pin=None, rule_filter=None):
    train=list(train); holdout=list(holdout)
    if not train or not holdout or len(train)+len(holdout)>2000 or not 1<=max_rules<=128 or min_support<2: raise ValueError('invalid corpus or limits')
    if sum(len(w) for w in train+holdout)>600000: raise ValueError('corpus byte limit')
    for w in train+holdout: decode(w)
    if set(train)&set(holdout): raise ValueError('train/holdout program types overlap')
    # Count distinct program types per rule, not repeated occurrences in a single type.
    counts=Counter()
    for w in sorted(set(train)):
        found=set()
        for i in range(0,len(w),3):
            for j in range(i+6,min(len(w),i+96)+1,3):
                frag=w[i:j]
                try: decode(frag)
                except FASError: continue
                found.add(frag)
        counts.update(found)
    rules=[] if previous is None else list(validate(previous,previous_pin))
    if len(rules)>max_rules: raise ValueError('previous exceeds budget')
    before=list(rules); candidates=sorted((w for w,n in counts.items() if n>=min_support and w not in rules),key=lambda w:(-counts[w]*(len(w)//3-1),w))[:128]
    # Greedy MDL on training only. Held-out report never selects rules.
    current=report(train,manifest_of(rules))['adaptive_frame_bytes_with_manifest']
    for w in candidates:
        if len(rules)>=max_rules: break
        if rule_filter is not None and not rule_filter(w): continue
        size=report(train,manifest_of(rules+[w]))['adaptive_frame_bytes_with_manifest']
        if size<current: rules.append(w); current=size
    m=manifest_of(rules); test=report(holdout,m); prev=report(holdout,manifest_of(before))
    return {'manifest':m,'manifest_sha256':digest(m),'previous_pin':previous_pin,'new_rules':rules[len(before):],'train':report(train,m),'holdout':test,'holdout_incremental_savings':prev['adaptive_frame_bytes_with_manifest']-test['adaptive_frame_bytes_with_manifest'],'authority':'none','requires_review':True}

def intervention(wire, initial, *, allow, concept='verification'):
    """Exact 2x2 intervention on native FAS shadow interpreter; no external side effects.
    Outcome = presence of an emitted concept (any new outbox entry). Binary finite difference.
    """
    from .language import CONCEPTS
    if concept not in CONCEPTS: raise ValueError('concept')
    rows=[]; receipts=[]
    for a in (0,1):
        for b in (0,1):
            s=deepcopy(initial); s['test']['status']='pass' if a else 'fail'
            if b: s['memory'][concept]=s['test']['id']
            else: s['memory'].pop(concept,None)
            r=run(packet(wire),s,allow=allow); y=int(len(r['state']['outbox'])>len(s['outbox']))
            rows.append((a,b,y)); receipts.append({'a':a,'b':b,'y':y,'receipt':r['receipt']})
    ys=[r[2] for r in rows]
    return {'interaction':ys[3]-ys[2]-ys[1]+ys[0],'pid':pid_min(rows),'outcome':'new outbox observation','rows':rows,'receipts':receipts,'scope':'synthetic local FAS interpreter; not cognitive causality'}


def grounded_overlay(train,holdout,*,allow,previous=None,previous_pin=None):
    """GRF gates rule discovery via actual native-interpreter counterfactuals.
    Held-out report is separate. Synthetic 2x2 data is not population evidence.
    """
    from .runtime import demo_state
    evidence={}
    def gate(w):
        try: r=intervention(w,demo_state(),allow=allow)
        except FASError: return False
        if r['interaction']==0 or r['pid']['synergy']<=1e-9: return False
        evidence[w]=r
        return True
    p=learn_overlay(train,holdout,previous=previous,previous_pin=previous_pin,rule_filter=gate)
    p['interventions']={w:evidence[w] for w in p['new_rules']}
    p['eligible_for_review']=bool(p['new_rules'] and p['holdout_incremental_savings']>0)
    return p
