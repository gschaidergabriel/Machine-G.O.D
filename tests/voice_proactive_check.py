import importlib.util, os, sys, tempfile
sp=importlib.util.spec_from_file_location("p",os.path.expanduser("~/mgd-sprache-wt/guest/opt/mgd/voice/proactive.py")); p=importlib.util.module_from_spec(sp); sp.loader.exec_module(p)
f=0
def t(n,ok):
    global f; print("PASS" if ok else "FAIL",n); f+=0 if ok else 1
base=dict(last_activity=0,last_spoken=0,spoken_times=[],unanswered=0,mic_on=True,busy=False,pings=0)
H=3600
t("idle after wait",p.decide(H,14,base)=="idle")
t("not before wait",p.decide(300,14,base) is None)
t("mic off silent",p.decide(H,14,dict(base,mic_on=False)) is None)
t("busy silent",p.decide(H,14,dict(base,busy=True)) is None)
t("quiet hours",p.decide(H,2,base) is None and p.decide(H,23,base) is None)
t("ping beats idle wait",p.decide(10,14,dict(base,pings=1))=="ping")
t("ping even at night",p.decide(10,3,dict(base,pings=1))=="ping")
t("backoff doubles",p.decide(1000,14,dict(base,unanswered=1)) is None and p.decide(1500,14,dict(base,unanswered=1))=="idle")
t("hourly cap",p.decide(H,14,dict(base,spoken_times=[H-100,H-200,H-300],last_spoken=0)) is None)
t("min gap",p.decide(H,14,dict(base,last_spoken=H-60)) is None)
d=tempfile.mkdtemp(); open(d+"/a.txt","w").write("Backup fertig\nmehr"); got=p.take_pings(d)
t("ping file taken and removed",got==["Backup fertig"] and not os.listdir(d))
said=[]; clock=[0.0]
pr=p.Proactive(said.append,lambda:True,lambda:False,"P",[],lambda:0.0,now=lambda:clock[0],hour=lambda:14)
p.OFF_FILE=d+"/nope"; clock[0]=H; r=pr.tick(); t("tick speaks",r=="idle" and len(said)==1)
clock[0]=H+60; t("tick not again",pr.tick() is None)
pr.touch(); t("touch resets",pr.unanswered==0)
print("VOICE-PROACTIVE-PASS" if not f else "VOICE-PROACTIVE-FAIL"); sys.exit(bool(f))
