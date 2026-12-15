import sys,json,collections
import scen,engines,bench
cfg=json.loads(sys.argv[1]); prof=sys.argv[2]
cat=collections.Counter(); first=0
for sd in range(1,11):
    xs,evs=scen.gen_stream(sd,3000,prof,True)
    e=engines.Engine(**cfg); W=[e.step(x) for x in xs]
    lab={}
    for ev in evs:
        for t in range(ev['t0'],ev['t0']+(ev['dur'] if ev['kind']!='persist' else 1)+3):
            lab.setdefault(t,[]).append(ev)
    for t,w in enumerate(W):
        if w<0: continue
        L=lab.get(t,[])
        if not L: cat['outside' if t>=60 else 'cold<60']+=1
        elif all(x['kind']=='decoy' for x in L): cat['decoy']+=1
        elif any(x['cell']==w for x in L): cat['ok/neutral']+=1
        else: cat['wrongcell_in_event']+=1
print(dict(cat))
