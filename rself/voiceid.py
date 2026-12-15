"""Speaker embedding + enrolment + verification. Stores embeddings only (self.db), never audio.
Backend 'mfcc-stats-v1': numpy-only (mean/std of log-mel cepstra + f0 stats). Weak but dependency-free.
A neural backend (ECAPA / WeSpeaker ONNX) plugs in via BACKENDS after Gabriel approves the install."""
import os
import numpy as np
from . import common

SR = 16000

def _mel_fb(n_mel=40, n_fft=512, sr=SR, fmin=60, fmax=7600):
    mel = lambda f: 2595 * np.log10(1 + f / 700)
    inv = lambda m: 700 * (10 ** (m / 2595) - 1)
    pts = inv(np.linspace(mel(fmin), mel(fmax), n_mel + 2))
    b = np.floor((n_fft + 1) * pts / sr).astype(int)
    fb = np.zeros((n_mel, n_fft // 2 + 1))
    for i in range(n_mel):
        l, c, r = b[i], b[i + 1], b[i + 2]
        for k in range(l, c): fb[i, k] = (k - l) / max(1, c - l)
        for k in range(c, r): fb[i, k] = (r - k) / max(1, r - c)
    return fb
_FB = _mel_fb()
_DCT = np.cos(np.pi / 40 * (np.arange(40) + .5)[None, :] * np.arange(1, 21)[:, None])

def _frames(x, n=400, h=160):
    if len(x) < n: x = np.pad(x, (0, n - len(x)))
    k = 1 + (len(x) - n) // h
    return np.lib.stride_tricks.as_strided(x, (k, n), (x.strides[0] * h, x.strides[0])).copy()

def _fbank80(x):
    """Kaldi-style 80-dim log-mel fbank. x: float32 mono 16kHz in [-1,1]. Returns (T, 80) float32."""
    fb = _mel_fb(80, 512, SR, 20, 8000)
    x = x * 32768.0
    fr = _frames(x)
    fr = fr - fr.mean(1, keepdims=True)
    fr = np.append(fr[:, 0:1], fr[:, 1:] - 0.97 * fr[:, :-1], axis=1)
    w = fr * np.hanning(400)
    P = np.abs(np.fft.rfft(w, 512)) ** 2
    m = np.log(np.maximum(P @ fb.T, 1.1920929e-7))
    m = m - m.mean(0, keepdims=True)
    return m.astype(np.float32)

def _f0(fr, thr=0.35):
    out = []
    for f in fr:
        f = f - f.mean()
        if np.dot(f, f) < 1e-6: continue
        ac = np.correlate(f, f, "full")[len(f) - 1:]
        lo, hi = SR // 400, SR // 70
        k = lo + int(np.argmax(ac[lo:hi]))
        if ac[k] / ac[0] > thr: out.append(SR / k)
    return out

def embed_mfcc(pcm):
    """pcm: float32 mono 16 kHz in [-1,1]. Returns (vec, n_voiced_frames) or (None, 0) if too little speech."""
    x = np.asarray(pcm, np.float32)
    x = np.append(x[0], x[1:] - 0.97 * x[:-1])
    fr = _frames(x)
    e = (fr ** 2).mean(1)
    voiced = e > max(1e-7, np.percentile(e, 60) * 0.5)
    if voiced.sum() < 25: return None, int(voiced.sum())
    w = fr[voiced] * np.hamming(400)
    P = np.abs(np.fft.rfft(w, 512)) ** 2
    m = np.log(P @ _FB.T + 1e-10) @ _DCT.T
    f0 = _f0(fr[voiced])
    f0s = [np.log(np.median(f0)), np.std(np.log(f0))] if len(f0) >= 8 else [np.log(150), 0.15]
    v = np.concatenate([m.mean(0), m.std(0), f0s]).astype(np.float32)
    return v, int(voiced.sum())

_WESPEAKER_SESS = None
_WESPEAKER_MODEL = os.path.expanduser("~/.local/share/retina-self/models/voxceleb_resnet34.onnx")

def _get_wespeaker_session():
    global _WESPEAKER_SESS
    if _WESPEAKER_SESS is None:
        import onnxruntime as ort
        so = ort.SessionOptions()
        so.intra_op_num_threads = 2
        _WESPEAKER_SESS = ort.InferenceSession(_WESPEAKER_MODEL, sess_options=so)
    return _WESPEAKER_SESS

def embed_wespeaker(pcm):
    """pcm: float32 mono 16 kHz in [-1,1]. Returns (256-d vec, n_frames) or (None, 0)."""
    x = np.asarray(pcm, np.float32)
    fr = _frames(x)
    e = (fr ** 2).mean(1)
    voiced = e > max(1e-7, np.percentile(e, 60) * 0.5)
    n_voiced = int(voiced.sum())
    if n_voiced < 25:
        return None, 0
    fbank = _fbank80(x)
    fbank = fbank[None, ...]
    sess = _get_wespeaker_session()
    emb = sess.run(None, {"feats": fbank})[0][0]
    norm = np.linalg.norm(emb) + 1e-9
    emb = (emb / norm).astype(np.float32)
    return emb, n_voiced

BACKENDS = {"mfcc-stats-v1": embed_mfcc, "wespeaker-resnet34": embed_wespeaker}
DEFAULT_BACKEND = os.environ.get("RETINA_SELF_VOICE_BACKEND", "wespeaker-resnet34" if os.path.exists(_WESPEAKER_MODEL) else "mfcc-stats-v1")

def _norm(v, mu, sd): return (v - mu) / sd

def _load(c, who, backend):
    rows = c.execute("SELECT kind,vec FROM voiceprint WHERE who=? AND backend=?", (who, backend)).fetchall()
    g = [np.frombuffer(b, np.float32) for k, b in rows if k == "enrol"]
    i = [np.frombuffer(b, np.float32) for k, b in rows if k == "impostor"]
    return g, i

def _model(g, i):
    """standardisation from all known vectors; centroid of enrolled; threshold between genuine (leave-one-out) and impostor scores.
    For 256-d embeddings (wespeaker), skip standardisation (mu=0, sd=1)."""
    allv = np.stack(g + i)
    dim = allv.shape[1]
    if dim == 256:
        mu = np.zeros(dim, np.float32)
        sd = np.ones(dim, np.float32)
    else:
        mu, sd = allv.mean(0), allv.std(0) + 1e-3
    G = np.stack([_norm(v, mu, sd) for v in g]); cen = G.mean(0)
    cos = lambda a, b: float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))
    gs = [cos(G[j], (G.sum(0) - G[j]) / max(1, len(G) - 1)) for j in range(len(G))] if len(G) > 1 else [1.0]
    isc = [cos(_norm(v, mu, sd), cen) for v in i]
    g10 = np.percentile(gs, 10); thr = (max(isc) + 0.65 * (g10 - max(isc))) if isc and g10 > max(isc) else (g10 + max(isc)) / 2 if isc else float(np.percentile(gs, 10)) - 0.05
    return mu, sd, cen, float(thr), gs, isc

def add(who, pcm, kind="enrol", backend=DEFAULT_BACKEND, note=""):
    v, n = BACKENDS[backend](pcm)
    if v is None: return False
    c = common.db()
    c.execute("INSERT INTO voiceprint(who,ts,backend,dim,vec,kind,note) VALUES(?,?,?,?,?,?,?)", (who, common.now(), backend, len(v), v.tobytes(), kind, note))
    c.commit(); c.close()
    return True

def verify(pcm, who=None, backend=DEFAULT_BACKEND, min_margin=0.0):
    """Return (label, score, thr). label = who or 'unknown'. Probabilistic; 'unknown' when weak or not enrolled."""
    if who is None:
        who = common.OWNER
    c = common.db(); g, i = _load(c, who, backend); c.close()
    if len(g) < 3: return "unknown", 0.0, None     # not enough enrolment clips
    v, n = BACKENDS[backend](pcm)
    if v is None: return "unknown", 0.0, None
    mu, sd, cen, thr, _, _ = _model(g, i)
    x = _norm(v, mu, sd)
    s = float(x @ cen / (np.linalg.norm(x) * np.linalg.norm(cen) + 1e-9))
    return (who if s >= thr + min_margin else "unknown"), round(s, 3), round(thr, 3)

def stats(who=None, backend=DEFAULT_BACKEND):
    if who is None:
        who = common.OWNER
    c = common.db(); g, i = _load(c, who, backend); c.close()
    if len(g) < 3: return {"enrolled": len(g), "impostors": len(i)}
    mu, sd, cen, thr, gs, isc = _model(g, i)
    return {"enrolled": len(g), "impostors": len(i), "thr": round(thr, 3), "genuine_loo_min": round(min(gs), 3),
            "impostor_max": round(max(isc), 3) if isc else None}
