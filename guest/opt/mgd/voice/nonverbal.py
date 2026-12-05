"""Human non-speech sound synthesis for Machine God voice module."""
import numpy as np

KINDS = ("breath_in", "breath_out", "hmm", "sigh", "cough", "laugh", "sniff", "throat_clear")

_SR = 22050
_DURATION = {
    "breath_in": 0.5, "breath_out": 1.2, "hmm": 1.2, "sigh": 1.5,
    "cough": 0.3, "laugh": 0.4, "sniff": 0.3, "throat_clear": 0.4
}

def _rng(seed):
    return np.random.default_rng(seed)

def _peak_normalize(x, max_peak=0.85):
    p = np.abs(x).max()
    if p > max_peak:
        x = x * (max_peak / p)
    return x.astype(np.float64)

def render(kind, sr, seed, intensity=0.5):
    if kind not in KINDS:
        raise ValueError(f"Unknown kind: {kind}")
    rng = _rng(seed)
    dur = int(sr * _DURATION.get(kind, 1.0))
    t = np.arange(dur) / sr
    intensity = np.clip(intensity, 0.1, 1.0)
    
    if kind == "breath_in":
        env = np.exp(-5 * (t / _DURATION["breath_in"]) ** 2)
        noise = rng.standard_normal(dur)
        freq = 800 + 2000 * (1 - t / _DURATION["breath_in"])
        b = 0.3 * intensity * np.sin(2 * np.pi * freq * t + rng.standard_normal(dur) * 0.5)
        x = noise * env * b
        
    elif kind == "breath_out":
        env = np.exp(-2 * (t / _DURATION["breath_out"]))
        noise = rng.standard_normal(dur)
        x = noise * 0.5 * env * (0.6 + 0.4 * intensity) * 2
        
    elif kind == "hmm":
        f0 = 120 + 100 * intensity + rng.standard_normal() * 5
        n_periods = dur * f0 / 2
        phase = 2 * np.pi * f0 * t + rng.standard_normal(dur) * 0.3
        glottal = 0.5 * (1 - np.cos(phase))
        formant1 = np.sin(2 * np.pi * 500 * t) * 0.3 + 0.5
        formant2 = np.sin(2 * np.pi * 1500 * t) * 0.15 + 0.4
        formant3 = np.sin(2 * np.pi * 2500 * t) * 0.1 + 0.2
        x = glottal * formant1 * formant2 * formant3 * intensity * 1.2
        
    elif kind == "sigh":
        f0_start = 150 + 50 * intensity
        f0_end = f0_start * 0.7
        f0 = f0_start - (f0_start - f0_end) * (t / _DURATION["sigh"])
        phase = 2 * np.pi * f0 * t
        sig = np.sin(phase)
        env = 1 - t / _DURATION["sigh"]
        x = sig * env * (0.7 + 0.3 * intensity)
        
    elif kind == "cough":
        attack = np.zeros(10)
        body = rng.standard_normal(int(dur - 20)) * 0.5 * intensity
        decay = np.exp(-np.linspace(0, 5, int(dur / 2)))
        x = np.concatenate([attack, body, decay])[:dur]
        x[:10] = np.hanning(10) * 3
        
    elif kind == "laugh":
        f0 = 180 + 60 * intensity + rng.standard_normal() * 10
        phase = 2 * np.pi * f0 * t
        glottal = 0.5 * (1 - np.cos(phase))
        formant1 = np.sin(2 * np.pi * 700 * t) * 0.25 + 0.6
        pulses = np.zeros(dur)
        per = max(1, int(sr / f0))
        for i in range(0, dur, per + 50):
            end_idx = min(i + 30, dur)
            pulses[i:end_idx] = np.hanning(end_idx - i)
        x = glottal * formant1 * pulses * intensity * 1.0
        
    elif kind == "sniff":
        env = np.zeros(dur)
        env[:int(dur * 0.3)] = np.linspace(0, 1, int(dur * 0.3))
        env[int(dur * 0.3):] = np.linspace(1, 0, dur - int(dur * 0.3))
        noise = rng.standard_normal(dur)
        x = noise * env * (0.5 + 0.5 * intensity)
        
    elif kind == "throat_clear":
        env_part = np.zeros(dur)
        env_len = min(int(dur * 0.4), dur)
        env_part[:env_len] = np.hanning(env_len) * 3
        env_part[env_len:] = np.exp(-5 * np.linspace(0, 1, dur - env_len))
        noise = rng.standard_normal(dur) * 0.3 * intensity
        x = env_part + noise
    
    x = _peak_normalize(x, 0.85)
    return x

def plan_for(sentence, state, params, seed):
    rng = _rng(seed)
    plan = []
    if not sentence or not params:
        return plan
    
    words = sentence.split()
    n_words = max(1, len(words))
    
    breath_prob = params.get("breath_prob", 0.5)
    hmm_prob = params.get("hmm_prob", 0.5)
    laugh_prob = params.get("laugh_prob", 0.3)
    
    emotion = state.get("emotion", "neutral")
    arousal = state.get("arousal", 0.5)
    
    if emotion == "shout":
        hmm_prob *= 0.3
    
    breath_intensity = 0.4 + 0.3 * arousal
    
    # Use pre-generated randoms for deterministic planning
    rand_vals = [rng.random() for _ in range(n_words + 5)]
    idx = 0
    
    last_i = 0
    for i in range(n_words):
        if rand_vals[idx] < breath_prob / n_words:
            plan.append({"kind": "breath_out" if i > 0 else "breath_in", "where": "inside", "at_char": i})
            last_i = i
        idx += 1
    
    if rand_vals[idx] < hmm_prob and emotion != "shout":
        plan.append({"kind": "hmm", "where": "after", "at_char": 0})
    idx += 1
    
    if rand_vals[idx] < laugh_prob:
        plan.append({"kind": "laugh", "where": "after", "at_char": last_i})
    idx += 1
    
    if rand_vals[idx] < 0.1:
        plan.append({"kind": "sniff", "where": "before", "at_char": 0})
    
    return plan

def mix_in(speech, sr, plan, seed):
    if not plan:
        return speech.astype(np.float64)
    
    rng = _rng(seed)
    result = speech.astype(np.float64).copy()
    max_peak = 0.85
    
    for item in plan:
        kind = item["kind"]
        where = item["where"]
        sound = render(kind, sr, seed + hash(kind) % 10000, 0.6)
        
        if where == "before":
            result = np.concatenate([sound, result])
        elif where == "after":
            result = np.concatenate([result, sound])
        elif where == "inside":
            idx = min(item.get("at_char", 0) * sr // 10, len(result))
            result = np.concatenate([result[:idx], sound, result[idx:]])
    
    p = np.abs(result).max()
    if p > max_peak:
        result = result * (max_peak / p)
    
    return result.astype(np.float64)