//! GRIDv2 hot path. std only. Mirrors gridv2/engines.py (Engine) operation-for-operation so that results are bit-identical
//! (no fused multiply-add, no fast-math; every float expression keeps the Python evaluation order).
pub const NC: usize = 10;

#[derive(Clone, Debug)]
pub struct Cfg {
    pub alpha_base: f64, pub alpha_burst: f64, pub burst_k: f64, pub alpha_sigma: f64, pub z_floor: f64,
    pub offset_weight: f64, pub zabs: f64, pub goal_bias: f64, pub lam: f64, pub gain: f64,
    pub fatigue_alpha: f64, pub recency_rate: f64,
    pub sig_warm: bool, pub cold_k: f64, pub cold_n: f64, pub z_eps: f64, pub eps_all: bool, pub mat: f64,
    pub acc: bool, pub hold_k: f64, pub hold_n: i32, pub acc_k: i32, pub refr: i32,
    pub ret_win: i32, pub ret_tol: f64,
}

impl Cfg {
    pub fn base() -> Cfg {
        Cfg { alpha_base: 0.10, alpha_burst: 0.60, burst_k: 3.0, alpha_sigma: 0.02, z_floor: 0.03, offset_weight: 0.4, zabs: 4.0,
              goal_bias: 0.15, lam: 0.7, gain: 1.0, fatigue_alpha: 0.5, recency_rate: 0.1,
              sig_warm: false, cold_k: 0.0, cold_n: 30.0, z_eps: 0.0, eps_all: false, mat: 0.0,
              acc: false, hold_k: 2.5, hold_n: 2, acc_k: 2, refr: 0, ret_win: 0, ret_tol: 0.25 }
    }
    /// FINAL = engines.FINAL (v2x)
    pub fn v2x() -> Cfg {
        let mut c = Cfg::base();
        c.sig_warm = true; c.offset_weight = 1.0; c.mat = 0.08; c.z_eps = 0.01; c.cold_k = 2.0; c.cold_n = 30.0;
        c.acc = true; c.hold_n = 1; c.hold_k = 3.0; c.zabs = 5.0;
        c
    }
    /// GRIDV2b: v2x + Pulsende-Erkennung (ret_win 4)
    pub fn v2xd() -> Cfg { let mut c = Cfg::v2x(); c.ret_win = 4; c }
    pub fn set(&mut self, k: &str, v: f64) -> bool {
        match k {
            "alpha_base" => self.alpha_base = v, "alpha_burst" => self.alpha_burst = v, "burst_k" => self.burst_k = v,
            "alpha_sigma" => self.alpha_sigma = v, "z_floor" => self.z_floor = v, "offset_weight" => self.offset_weight = v,
            "zabs" => self.zabs = v, "goal_bias" => self.goal_bias = v, "lam" => self.lam = v, "gain" => self.gain = v,
            "fatigue_alpha" => self.fatigue_alpha = v, "recency_rate" => self.recency_rate = v,
            "sig_warm" => self.sig_warm = v != 0.0, "cold_k" => self.cold_k = v, "cold_n" => self.cold_n = v,
            "z_eps" => self.z_eps = v, "eps_all" => self.eps_all = v != 0.0, "mat" => self.mat = v,
            "acc" => self.acc = v != 0.0, "hold_k" => self.hold_k = v, "hold_n" => self.hold_n = v as i32,
            "acc_k" => self.acc_k = v as i32, "refr" => self.refr = v as i32,
            "ret_win" => self.ret_win = v as i32, "ret_tol" => self.ret_tol = v,
            _ => return false,
        }
        true
    }
}

#[derive(Clone)]
pub struct Engine {
    pub c: Cfg,
    pub init: bool,
    pub base: [f64; NC], pub sigma: [f64; NC], pub cells: [f64; NC], pub rec: [f64; NC], pub scores: [f64; NC],
    pub max_score: f64, pub thresh: f64, pub steps: u64, pub nobs: u64, pub last: i32,
    cnt: [i32; NC], blk: [i32; NC], zsum: [f64; NC], sgn: [i32; NC], pb: [f64; NC], age: [i64; NC],
}

#[inline(always)]
fn clamp(v: f64, lo: f64, hi: f64) -> f64 { if v < lo { lo } else if v > hi { hi } else { v } }

impl Engine {
    pub fn new(c: Cfg) -> Engine {
        Engine { c, init: false, base: [0.0; NC], sigma: [0.0; NC], cells: [0.0; NC], rec: [0.0; NC], scores: [0.0; NC],
                 max_score: 0.0, thresh: 0.0, steps: 0, nobs: 0, last: -1,
                 cnt: [0; NC], blk: [0; NC], zsum: [0.0; NC], sgn: [0; NC], pb: [0.0; NC], age: [1_000_000; NC] }
    }
    pub fn reset(&mut self) { *self = Engine::new(self.c.clone()); }

    /// One step. `sig = None` is an autonomous tick. Returns winner index or -1 (ABSTAIN).
    pub fn step(&mut self, sig: Option<&[f64; NC]>) -> i32 {
        self.steps += 1;
        let c = &self.c;
        let sig = match sig {
            None => {
                for i in 0..NC {
                    let v = c.lam * self.cells[i];
                    self.cells[i] = clamp(v, -1.0, 4.0);
                    self.rec[i] *= 1.0 - c.recency_rate;
                }
                return -1;
            }
            Some(s) => s,
        };
        let mut x = [0.0f64; NC];
        for i in 0..NC { x[i] = clamp(sig[i], 0.0, 1.0); }
        if !self.init { self.base = x; self.init = true; return -1; }
        let (ab, abu, bk, mut asg, zf) = (c.alpha_base, c.alpha_burst, c.burst_k, c.alpha_sigma, c.z_floor);
        let (ow, fa, rr) = (c.offset_weight, c.fatigue_alpha, c.recency_rate);
        let mut best: i32 = -1;
        let mut bs = 0.0f64;
        let mut drive = [0.0f64; NC];
        self.nobs += 1;
        if c.sig_warm {
            let w = 1.0 / ((self.nobs + 1) as f64);
            if w > asg { asg = w; }
        }
        for i in 0..NC {
            let d = x[i] - self.base[i];
            let ad = if d >= 0.0 { d } else { -d };
            let w = if d < 0.0 { ow } else { 1.0 };
            let mut sg = self.sigma[i] + zf;
            let sg_z;
            if c.z_eps != 0.0 {
                sg_z = self.sigma[i] + c.z_eps;
                if c.eps_all { sg = sg_z; }
            } else { sg_z = sg; }
            let mut s = (w * ad / sg_z) * (1.0 - fa * self.rec[i]);
            let mut hold = false;
            let mut reb = false;
            if c.acc {
                let zs = d / sg_z;
                let az = if zs >= 0.0 { zs } else { -zs };
                let sgn_now = if d >= 0.0 { 1 } else { -1 };
                if az >= c.hold_k && (self.cnt[i] == 0 || self.sgn[i] == sgn_now) {
                    self.cnt[i] += 1;
                    self.zsum[i] += az;
                    self.sgn[i] = sgn_now;
                    if self.cnt[i] >= c.acc_k {
                        let zacc = self.zsum[i] / (self.cnt[i] as f64).sqrt();
                        let sa = zacc * (1.0 - fa * self.rec[i]);
                        if sa > s { s = sa; }
                    }
                    let mut hn = c.hold_n;
                    if c.ret_win != 0 && d < 0.0 && self.age[i] <= c.ret_win as i64
                        && (x[i] - self.pb[i]).abs() <= c.ret_tol * (self.base[i] - self.pb[i]).abs() { hn = 0; }
                    hold = self.cnt[i] <= hn;
                    if self.cnt[i] > hn { self.cnt[i] = 0; self.zsum[i] = 0.0; reb = true; }
                } else { self.cnt[i] = 0; self.zsum[i] = 0.0; }
            }
            if c.mat != 0.0 && w * ad < c.mat { s = 0.0; }
            if self.blk[i] > 0 { s = 0.0; self.blk[i] -= 1; }
            self.scores[i] = s;
            drive[i] = w * ad;
            if best < 0 || s > bs { best = i as i32; bs = s; }
            let mut a = if ad > bk * sg { abu } else { ab };
            if c.acc {
                if hold { a = 0.0; } else if reb { a = 1.0; } else if self.cnt[i] == 0 && ad > bk * sg { a = abu; }
            }
            if c.ret_win != 0 {
                if reb { self.pb[i] = self.base[i]; self.age[i] = 0; } else { self.age[i] += 1; }
            }
            self.base[i] += a * d;
            let mut cap = bk * sg;
            if ad < cap { cap = ad; }
            self.sigma[i] += asg * (cap - self.sigma[i]);
        }
        let mut th = c.zabs * (1.0 - c.goal_bias * x[6]);
        if c.cold_k != 0.0 { th *= 1.0 + c.cold_k / (1.0 + (self.nobs as f64) / c.cold_n); }
        self.max_score = bs; self.thresh = th;
        let win: i32 = if bs >= th { best } else { -1 };
        self.last = win;
        if win >= 0 && c.refr != 0 { self.blk[win as usize] = c.refr; }
        for i in 0..NC {
            let v = c.lam * self.cells[i] + c.gain * drive[i];
            self.cells[i] = clamp(v, -1.0, 4.0);
            let wv = if i as i32 == win { 1.0 } else { 0.0 };
            self.rec[i] += rr * (wv - self.rec[i]);
        }
        win
    }
}

// ---- C ABI (ctypes): gv2_new(mode 0=base,1=v2x,2=v2xd) -> handle; gv2_step(h, x[10] or NULL, out[3]) -> winner; gv2_cells(h,out[10]); gv2_free(h)
#[no_mangle]
pub extern "C" fn gv2_new(mode: i32) -> *mut Engine {
    Box::into_raw(Box::new(Engine::new(if mode == 0 { Cfg::base() } else if mode == 2 { Cfg::v2xd() } else { Cfg::v2x() })))
}
/// # Safety: h from gv2_new; x NULL or 10 doubles; out NULL or 3 doubles (max_score, thresh, steps).
#[no_mangle]
pub unsafe extern "C" fn gv2_step(h: *mut Engine, x: *const f64, out: *mut f64) -> i32 {
    let e = &mut *h;
    let w = if x.is_null() { e.step(None) } else { let a = &*(x as *const [f64; NC]); e.step(Some(a)) };
    if !out.is_null() { *out = e.max_score; *out.add(1) = e.thresh; *out.add(2) = e.steps as f64; }
    w
}
#[no_mangle]
pub unsafe extern "C" fn gv2_cells(h: *mut Engine, out: *mut f64) { let e = &*h; for i in 0..NC { *out.add(i) = e.cells[i]; } }
#[no_mangle]
pub unsafe extern "C" fn gv2_free(h: *mut Engine) { if !h.is_null() { drop(Box::from_raw(h)); } }

// ---- state export/import: flat f64[84] = base,sigma,cells,rec,zsum,cnt,sgn,blk (8x10) + init,steps,nobs,last
pub const STATE_LEN: usize = 104; // 84 (alt) + pb[10] + age[10]
#[no_mangle]
pub extern "C" fn gv2_state_len() -> i32 { STATE_LEN as i32 }
impl Engine {
    pub fn export(&self, o: &mut [f64; STATE_LEN]) {
        for i in 0..NC {
            o[i] = self.base[i]; o[10 + i] = self.sigma[i]; o[20 + i] = self.cells[i]; o[30 + i] = self.rec[i];
            o[40 + i] = self.zsum[i]; o[50 + i] = self.cnt[i] as f64; o[60 + i] = self.sgn[i] as f64; o[70 + i] = self.blk[i] as f64;
        }
        o[80] = if self.init { 1.0 } else { 0.0 }; o[81] = self.steps as f64; o[82] = self.nobs as f64; o[83] = self.last as f64;
        for i in 0..NC { o[84 + i] = self.pb[i]; o[94 + i] = self.age[i] as f64; }
    }
    pub fn import(&mut self, s: &[f64; STATE_LEN]) {
        for i in 0..NC {
            self.base[i] = s[i]; self.sigma[i] = s[10 + i]; self.cells[i] = s[20 + i]; self.rec[i] = s[30 + i];
            self.zsum[i] = s[40 + i]; self.cnt[i] = s[50 + i] as i32; self.sgn[i] = s[60 + i] as i32; self.blk[i] = s[70 + i] as i32;
        }
        self.init = s[80] != 0.0; self.steps = s[81] as u64; self.nobs = s[82] as u64; self.last = s[83] as i32;
        for i in 0..NC { self.pb[i] = s[84 + i]; self.age[i] = s[94 + i] as i64; }
    }
}
#[no_mangle]
pub unsafe extern "C" fn gv2_get_state(h: *mut Engine, out: *mut f64) { let e = &*h; e.export(&mut *(out as *mut [f64; STATE_LEN])); }
#[no_mangle]
pub unsafe extern "C" fn gv2_set_state(h: *mut Engine, s: *const f64) { let e = &mut *h; e.import(&*(s as *const [f64; STATE_LEN])); }
