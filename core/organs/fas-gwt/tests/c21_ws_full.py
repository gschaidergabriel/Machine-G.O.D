import sys, os, tempfile; sys.path.insert(0, __file__.rsplit('/tests/', 1)[0])
d = tempfile.mkdtemp(); os.environ["MG_FASGWT_MAX_EVENTS"] = "3"
import server as S
S.DB, S.ECA_DB, S.MOMENTS_DB, S.ECA_R_DB = d + "/ws.sqlite", d + "/eca.sqlite", d + "/eca.sqlite", d + "/eca-r.sqlite"
o = S.Organ(); n0 = o.eca.n
for i in range(12):
    o.observe({"event_key": f"f:{i}", "frame": {"winner": "G6", "abstain": True, "max_score": .14, "thresh": .5, "step": i}})
assert o.ws_full > 0, "workspace should have hit its cap"
assert o.eca.n > n0, "ECA must keep evaluating when the workspace is full"
assert o.eca_errors == 0 and o.eca_r_errors == 0 and o.eca_r.n > 0, (o.eca_errors, o.eca_r_errors)
print("C21 full workspace does not starve ECA: ws_full", o.ws_full, "eca steps", o.eca.n - n0)
