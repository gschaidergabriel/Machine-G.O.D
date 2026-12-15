"""gridv2/engines.py -- list-based GRID10 v2 engine with switchable hypotheses (H*). 'base' config == frozen baseline
(bit-identical to ~/frank-grid/grid_v2.py, checked by parity_base() in bench.py)."""
NC = 10
from math import sqrt as _sqrt
BASE = dict(alpha_base=0.10, alpha_burst=0.60, burst_k=3.0, alpha_sigma=0.02, z_floor=0.03, offset_weight=0.4, zabs=4.0,
            goal_bias=0.15, lam=0.7, gain=1.0, fatigue_alpha=0.5, recency_rate=0.1,
            # hypotheses (all off == baseline)
            sig_warm=0, li=0.0, margin=0.0, hys=0.0, cold_k=0.0, cold_n=30.0, cm=0.0, sig_up=0.0, floor_rel=0.0, z_eps=0.0, eps_all=0, mat=0.0, acc=0, hold_k=2.5, hold_n=2, acc_k=2, refr=0,
            # GRIDV2b (real-data variants; 0 == v2x behaviour)
            acc_up_only=0, hold_n_dn=-1, once=0, ret_win=0, ret_tol=0.25,
            # GRIDV2c: zeitbasiertes Rueckkehrfenster (Sekunden); 0 == aus (Standardverhalten bitgenau unveraendert)
            ret_time_s=0.0)


class Engine:
    def __init__(self, **cfg):
        self.c = dict(BASE, **cfg)
        self.reset()

    def reset(self):
        self.init = False
        self.base = [0.0] * NC
        self.sigma = [0.0] * NC
        self.cells = [0.0] * NC
        self.rec = [0.0] * NC
        self.scores = [0.0] * NC
        self.max_score = 0.0
        self.thresh = 0.0
        self.steps = 0
        self.nobs = 0
        self.last = -1
        self.cnt = [0] * NC
        self.blk = [0] * NC
        self.zsum = [0.0] * NC
        self.sgn = [0] * NC
        self.pb = [0.0] * NC
        self.age = [10 ** 6] * NC
        self.tpb = [-1e18] * NC

    def step(self, sig, t=None):
        c = self.c
        self.steps += 1
        if sig is None:
            lam, rr = c["lam"], c["recency_rate"]
            for i in range(NC):
                v = lam * self.cells[i]
                self.cells[i] = -1.0 if v < -1.0 else 4.0 if v > 4.0 else v
                self.rec[i] *= 1 - rr
            return -1
        x = [0.0 if v < 0.0 else 1.0 if v > 1.0 else v for v in sig]
        if not self.init:
            self.base = list(x)
            self.init = True
            return -1
        ab, abu, bk, asg, zf = c["alpha_base"], c["alpha_burst"], c["burst_k"], c["alpha_sigma"], c["z_floor"]
        ow, fa, rr = c["offset_weight"], c["fatigue_alpha"], c["recency_rate"]
        base, sigma, rec = self.base, self.sigma, self.rec
        best, bs = -1, 0.0
        drive = [0.0] * NC
        sc = self.scores
        self.nobs = getattr(self, "nobs", 0) + 1
        if c["sig_warm"]:
            asg = max(asg, 1.0 / (self.nobs + 1))
        cm = c["cm"]
        if cm:
            es = sorted(x[i] - base[i] for i in range(NC))
            med = 0.5 * (es[4] + es[5])
        fr, hys = c["floor_rel"], c["hys"]
        for i in range(NC):
            d = x[i] - base[i]
            if cm:
                dd = d - cm * med
            else:
                dd = d
            ad = d if d >= 0 else -d
            add = dd if dd >= 0 else -dd
            w = ow if dd < 0 else 1.0
            sg = sigma[i] + zf
            if c["z_eps"]:
                sg_z = sigma[i] + c["z_eps"]
                if c["eps_all"]:
                    sg = sg_z
            else:
                sg_z = sg
            s = (w * add / sg_z) * (1 - fa * rec[i])
            hold = False
            reb = False
            if c["acc"]:
                zs = d / sg_z  # signed z of this step
                az = zs if zs >= 0 else -zs
                sgn_now = 1 if d >= 0 else -1
                if az >= c["hold_k"] and (self.cnt[i] == 0 or self.sgn[i] == sgn_now) and not (c["acc_up_only"] and d < 0):
                    self.cnt[i] += 1
                    self.zsum[i] += az
                    self.sgn[i] = sgn_now
                    if self.cnt[i] >= c["acc_k"]:
                        zacc = self.zsum[i] / (_sqrt(self.cnt[i]))
                        sa = zacc * (1 - fa * rec[i])
                        if sa > s:
                            s = sa
                    hn = c["hold_n_dn"] if (c["hold_n_dn"] >= 0 and d < 0) else c["hold_n"]
                    rt = c["ret_time_s"]
                    inwin = (t - self.tpb[i]) <= rt if (rt and t is not None) else self.age[i] <= c["ret_win"]
                    if (c["ret_win"] or rt) and d < 0 and inwin and abs(x[i] - self.pb[i]) <= c["ret_tol"] * abs(base[i] - self.pb[i]):
                        hn = 0  # GRIDV2b: Rueckkehr auf die Basis VOR einer frischen Rebaseline = Pulsende: sofort neu setzen, kein Halten/keine Doppel-Evidenz
                    hold = self.cnt[i] <= hn
                    if self.cnt[i] > hn:
                        self.cnt[i] = 0
                        self.zsum[i] = 0.0
                        reb = True
                else:
                    self.cnt[i] = 0
                    self.zsum[i] = 0.0
            if c["once"] and (reb or self.cnt[i] >= 2) and i == self.last and (d < 0 or c["once"] == 2):
                s = 0.0  # GRIDV2b: ein Evidenz-Episode alarmiert nur einmal (1: nur Abwaerts-Episoden, 2: beide Richtungen)
            if c["mat"] and w * add < c["mat"]:
                s = 0.0
            if self.blk[i] > 0:
                s = 0.0
                self.blk[i] -= 1
            if hys and i == self.last:
                s *= 1 + hys
            sc[i] = s
            drive[i] = w * ad
            if best < 0 or s > bs:
                best, bs = i, s
            a = abu if ad > bk * sg else ab
            if c["acc"]:
                if hold:
                    a = 0.0
                elif reb:
                    a = 1.0
                elif self.cnt[i] == 0 and ad > bk * sg:
                    a = abu
            if c["ret_win"] or c["ret_time_s"]:
                if reb:
                    self.pb[i] = base[i]
                    self.age[i] = 0
                    self.tpb[i] = t if t is not None else -1e18
                else:
                    self.age[i] += 1
            base[i] += a * d
            cap = bk * sg
            if ad < cap:
                cap = ad
            sigma[i] += asg * (cap - sigma[i]) if cap >= sigma[i] or not c["sig_up"] else c["sig_up"] * (cap - sigma[i])
        th = c["zabs"] * (1 - c["goal_bias"] * x[6])
        if c["cold_k"]:
            th *= 1 + c["cold_k"] / (1 + self.nobs / c["cold_n"])
        li = c["li"]
        if li or c["margin"]:
            s2 = 0.0
            for i in range(NC):
                if i != best and sc[i] > s2:
                    s2 = sc[i]
            if li:
                bs = bs - li * s2
            if c["margin"] and bs < c["margin"] * s2:
                bs = -1.0
        self.max_score, self.thresh = bs, th
        win = best if bs >= th else -1
        self.last = win
        if win >= 0 and c["refr"]:
            self.blk[win] = c["refr"]
        lam, gain, cells = c["lam"], c["gain"], self.cells
        for i in range(NC):
            v = lam * cells[i] + gain * drive[i]
            cells[i] = -1.0 if v < -1.0 else 4.0 if v > 4.0 else v
            rec[i] += rr * ((1.0 if i == win else 0.0) - rec[i])
        return win


def make(name):
    return VARIANTS[name]()


VARIANTS = {"base": lambda: Engine()}


def reg(name, **cfg):
    VARIANTS[name] = lambda: Engine(**cfg)
    return name


FINAL = dict(sig_warm=1, offset_weight=1.0, mat=0.08, z_eps=0.01, cold_k=2.0, cold_n=30.0, acc=1, hold_n=1, hold_k=3.0, zabs=5.0)
reg("v2x", **FINAL)

# GRIDV2b: v2x + sofortige Rebaseline bei Abwaerts-Ausreissern (kein Halten/keine 2-Schritt-Evidenz fuer Rueckgaenge) -- Auswahl auf Tune-Haelfte der echten Daten
reg("v2xb", **dict(FINAL, hold_n_dn=0))
# GRIDV2b: v2x + eine Abwaerts-Evidenz-Episode alarmiert nur einmal (Ausspruch: kein Doppelalarm beim Puls-Ende)
reg("v2xc", **dict(FINAL, once=1))
reg("v2xd", **dict(FINAL, ret_win=4))
reg("v2xd_t", **dict(FINAL, ret_win=4, ret_time_s=720.0))  # GRIDV2c: zeitbasiert (4 x 180 s), faellt ohne Zeitstempel auf ret_win=4 Schritte zurueck
