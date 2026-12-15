import json,hmac,hashlib,urllib.request,re,sys
P=int(sys.argv[1]); AK=sys.argv[2]
def hk(a): return "op-%s-%s"%(a,hmac.new(AK.encode(),a.encode(),hashlib.sha256).hexdigest()[:24])
def rq(m,p,b=None,h=None):
    hh={"X-Omnipool":"1"};hh.update(h or {})
    if b is not None: hh["Content-Type"]="application/json"
    r=urllib.request.Request("http://127.0.0.1:%d%s"%(P,p),None if b is None else json.dumps(b).encode(),hh,method=m)
    try:
        x=urllib.request.urlopen(r,timeout=20); return x.status,x.read().decode()
    except urllib.error.HTTPError as e: return e.code,e.read().decode()
res=[]
def chk(n,ok): res.append(ok); print(("PASS " if ok else "FAIL ")+n)
c,t=rq("GET","/api/status"); full=[hk(a) for a in json.loads(t)["harness"]]
chk("status 200",c==200); chk("status enthaelt keinen vollen Key",not any(k in t for k in full) and not any(re.search(r"op-[a-z_]+-[0-9a-f]{24}",t) for _ in [0]))
chk("status: key nur Kurzform",all("..." in v["key"] for v in json.loads(t)["harness"].values()))
c,t=rq("POST","/v1/register",{"name":"machine_god"}); chk("register machine_god (aktiv) ohne key",c==200 and "key" not in json.loads(t) and "key_hint" in t)
c,t=rq("POST","/v1/register",{"name":"newapp"}); d=json.loads(t); chk("register newapp 1. Mal gibt key",d.get("key")==hk("newapp") and d["status"]=="pending")
c,t=rq("POST","/v1/register",{"name":"newapp"}); chk("register newapp 2. Mal ohne key","key" not in json.loads(t))
c,t=rq("GET","/api/status"); full=[hk(a) for a in json.loads(t)["harness"]]; chk("status nach register ohne Keys",not any(k in t for k in full))
c,t=rq("GET","/v1/offer",h={"X-Omnipool":"0"}); chk("offer ohne Keys",not any(k in t for k in full))
for p in ("/api/ping","/api/clients","/api/connect","/api/settings","/api/keys","/api/export"):
    c,t=rq("GET",p); chk("GET %s (%s) ohne Keys"%(p,c),not any(k in t for k in full) and "op-testtest" not in t)
c,t=rq("GET","/v1/models",h={"Authorization":"Bearer "+hk("machine_god")}); chk("/v1/models mit machine_god-Key 200 (%s)"%c,c==200)
c,t=rq("GET","/v1/models",h={"Authorization":"Bearer "+hk("newapp")}); chk("/v1/models newapp (aus) 403",c==403)
c,t=rq("GET","/v1/models",h={"Authorization":"Bearer op-machine_god-"+"0"*24}); chk("falscher Key 401",c==401)
print("ALLE OK" if all(res) else "FEHLER"); sys.exit(0 if all(res) else 1)
