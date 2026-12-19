"""ROC benchmark for ECA variants B/C/D with label independent of internals."""
import argparse, pathlib, random, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tests"))
from common import POOL, ALLOW, demo_state
from fas.eca import ECA
clip = lambda v: 0. if v < 0 else 1. if v > 1 else v
ap = argparse.ArgumentParser(); ap.add_argument("--episodes", type=int, default=400); ap.add_argument("--seed", type=int, default=1); a = ap.parse_args()
rng = random.Random(a.seed); on_vals = [i/100 for i in range(10, 101, 5)]; variants = ['B', 'C', 'D']
eps = []
for _ in range(a.episodes):
 c, p = rng.random(), rng.random()
 eps.append((1 if c>.5 and p>.5 else 0, clip(c+rng.gauss(0,.15)), clip(p+rng.gauss(0,.15))))
cache = {v: {oi: [] for oi in range(len(on_vals))} for v in variants}
for v in variants:
 for oi, on in enumerate(on_vals):
  off = min(0.25, on - 0.05)
  for y, c_obs, p_obs in eps:
   m = ECA(demo_state('pass'), POOL, allow=ALLOW, variant=v, on=on, off=off)
   m.observe({'conflict': c_obs}, P=p_obs)
   cache[v][oi].append(int(any(m.evaluate()['fired'] for _ in range(30))))
def auc(v):
 tpr, fpr = [], []
 for oi in range(len(on_vals)):
  pos = [f for (y,_,_), f in zip(eps, cache[v][oi]) if y == 1]
  neg = [f for (y,_,_), f in zip(eps, cache[v][oi]) if y == 0]
  tpr.append(sum(pos)/len(pos) if pos else 0.); fpr.append(sum(neg)/len(neg) if neg else 0.)
 pts = sorted([(0.,0.)] + list(zip(fpr, tpr)) + [(1.,1.)])
 return sum((pts[i+1][0]-pts[i][0])*(pts[i+1][1]+pts[i][1])/2 for i in range(len(pts)-1))
aucs = {v: auc(v) for v in variants}
bs_rng = random.Random(a.seed); diffs_cb, diffs_dc = [], []
for _ in range(200):
 idx = [bs_rng.randrange(a.episodes) for _ in range(a.episodes)]; auc_b = {}
 for v in variants:
  tpr, fpr = [], []
  for oi in range(len(on_vals)):
   pos = [cache[v][oi][i] for i in idx if eps[i][0] == 1]
   neg = [cache[v][oi][i] for i in idx if eps[i][0] == 0]
   tpr.append(sum(pos)/len(pos) if pos else 0.); fpr.append(sum(neg)/len(neg) if neg else 0.)
  pts = sorted([(0.,0.)] + list(zip(fpr, tpr)) + [(1.,1.)])
  auc_b[v] = sum((pts[i+1][0]-pts[i][0])*(pts[i+1][1]+pts[i][1])/2 for i in range(len(pts)-1))
 diffs_cb.append(auc_b['C'] - auc_b['B']); diffs_dc.append(auc_b['D'] - auc_b['C'])
diffs_cb.sort(); diffs_dc.sort(); lo_cb, hi_cb = diffs_cb[4], diffs_cb[195]; lo_dc, hi_dc = diffs_dc[4], diffs_dc[195]
print(f"AUC B={aucs['B']:.3f} C={aucs['C']:.3f} D={aucs['D']:.3f}")
print(f"DELTA C-B={sum(diffs_cb)/200:.3f} CI=[{lo_cb:.3f},{hi_cb:.3f}]")
print(f"DELTA D-C={sum(diffs_dc)/200:.3f} CI=[{lo_dc:.3f},{hi_dc:.3f}]")