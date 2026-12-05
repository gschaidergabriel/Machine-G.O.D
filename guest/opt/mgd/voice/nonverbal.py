"""Human non-speech sound synthesis for Machine God voice module."""
import numpy as np

KINDS = ("breath_in", "breath_out", "hmm", "sigh", "cough", "laugh", "sniff", "throat_clear")

_SR = 22050
_DURATION = {
    "breath_in": 1.0, "breath_out": 1.4, "hmm": 1.2, "sigh": 1.5,
    "cough": 0.4, "laugh": 1.0, "sniff": 0.3, "throat_clear": 0.4
}

def _rng(seed):
    return np.random.default_rng(seed)

def _peak_normalize(x, max_peak=0.85):
    p = np.abs(x).max()
    if p > max_peak:
        x = x * (max_peak / p)
    return x.astype(np.float64)

def _lowpass(x, sr, cutoff):
    """Simple FIR lowpass filter."""
    nyquist = sr / 2
    norm_cutoff = cutoff / nyquist
    N = 101
    n = np.arange(N) - (N - 1) / 2
    h = np.sinc(2 * norm_cutoff * n)
    h *= np.hanning(N)
    h /= h.sum()
    return np.convolve(x, h, mode='same')

def _apply_intensity(x, intensity):
    """Scale signal by intensity, ensuring monotonic RMS."""
    return x * intensity

def _peak_for_intensity(intensity):
    """Peak level that grows with intensity: 0.2 + 0.6*intensity."""
    return 0.2 + 0.6 * np.clip(intensity, 0.1, 1.0)

def render(kind, sr, seed, intensity=0.5):
    if kind not in KINDS:
        raise ValueError(f"Unknown kind: {kind}")
    rng = _rng(seed)
    dur = int(sr * _DURATION.get(kind, 1.0))
    t = np.arange(dur) / sr
    intensity = np.clip(intensity, 0.1, 1.0)
    
    if kind == "breath_in":
        # Soft attack: >=40ms ramp, use raised cosine for smoother attack
        # Lowpass filter smears the attack, so use 80ms raised cosine to ensure >=30ms to 50%
        attack_samples = int(sr * 0.08)  # 80ms
        env = np.ones(dur)
        env[:attack_samples] = 0.5 * (1 - np.cos(np.pi * np.arange(attack_samples) / attack_samples))
        env[attack_samples:] = np.exp(-3 * (t[attack_samples:] / _DURATION["breath_in"]))
        noise = rng.standard_normal(dur)
        noise = _lowpass(noise, sr, 2500)
        base = noise * env
        x = _apply_intensity(base, 0.3 + 0.5 * intensity)
        x = _peak_normalize(x, _peak_for_intensity(intensity))
        
    elif kind == "breath_out":
        attack_samples = int(sr * 0.08)  # 80ms
        env = np.ones(dur)
        env[:attack_samples] = 0.5 * (1 - np.cos(np.pi * np.arange(attack_samples) / attack_samples))
        env[attack_samples:] = np.exp(-2 * (t[attack_samples:] / _DURATION["breath_out"]))
        noise = rng.standard_normal(dur)
        noise = _lowpass(noise, sr, 3000)
        base = noise * env
        x = _apply_intensity(base, 0.3 + 0.5 * intensity)
        x = _peak_normalize(x, _peak_for_intensity(intensity))
        
    elif kind == "hmm":
        # Low pitch, voiced, dark (centroid < 1500 Hz)
        # Steady harmonic-rich tone at 110-180 Hz with slight vibrato
        # Seed-dependent variation in base pitch and vibrato
        f0_base = 110 + 60 * intensity + rng.standard_normal() * 3
        # Slight vibrato: 5 Hz, +/- 2-4 Hz (seed-dependent)
        vibrato_depth = 2 + rng.random() * 2
        vibrato = vibrato_depth * np.sin(2 * np.pi * 5 * t)
        f0 = f0_base + vibrato
        phase = 2 * np.pi * np.cumsum(f0) / sr
        glottal = 0.5 * (1 - np.cos(phase))
        # Lowpass the glottal source around 800 Hz to make it dark
        glottal = _lowpass(glottal, sr, 800)
        # Formants but kept dark
        formant1 = np.sin(2 * np.pi * 450 * t) * 0.3 + 0.6
        formant2 = np.sin(2 * np.pi * 1200 * t) * 0.15 + 0.5
        formant3 = np.sin(2 * np.pi * 2200 * t) * 0.1 + 0.3
        base = glottal * formant1 * formant2 * formant3
        x = _apply_intensity(base, intensity)
        x = _peak_normalize(x, _peak_for_intensity(intensity))
        
    elif kind == "sigh":
        # Brightness or pitch falls over the sound
        f0_start = 160 + 50 * intensity + rng.standard_normal() * 8
        f0_end = f0_start * 0.6
        f0 = f0_start - (f0_start - f0_end) * (t / _DURATION["sigh"])
        phase = 2 * np.pi * np.cumsum(f0) / sr
        sig = np.sin(phase)
        env = 1 - 0.7 * (t / _DURATION["sigh"])
        base = sig * env
        x = _apply_intensity(base, 0.6 + 0.3 * intensity)
        x = _peak_normalize(x, _peak_for_intensity(intensity))
        
    elif kind == "cough":
        # Sharp onset, wideband, short decay to <20% at end
        attack_samples = int(sr * 0.005)  # 5ms sharp attack
        body_samples = int(sr * 0.15)    # 150ms body
        decay_samples = dur - attack_samples - body_samples
        
        attack = np.linspace(0, 1, attack_samples)
        body = rng.standard_normal(body_samples) * 0.6
        decay_env = np.exp(-np.linspace(0, 6, decay_samples))
        decay = rng.standard_normal(decay_samples) * decay_env * 0.4
        
        base = np.concatenate([attack, body, decay])[:dur]
        base[:attack_samples] *= 3  # Sharp onset
        x = _apply_intensity(base, intensity)
        x = _peak_normalize(x, _peak_for_intensity(intensity))
        
    elif kind == "laugh":
        # At least 3 voiced pulses 150-300ms apart (test checks 100-400ms)
        f0 = 180 + 60 * intensity
        phase = 2 * np.pi * f0 * t
        glottal = 0.5 * (1 - np.cos(phase))
        formant1 = np.sin(2 * np.pi * 700 * t) * 0.25 + 0.6
        
        # Create pulses with 150-300ms spacing
        pulses = np.zeros(dur)
        # Generate 4-5 pulses with random spacing in 150-300ms range
        pulse_gaps = rng.uniform(0.15, 0.3, size=5)  # 150-300ms
        pulse_starts = np.cumsum([0] + list(pulse_gaps[:-1])) * sr
        pulse_starts = pulse_starts.astype(int)
        pulse_starts = pulse_starts[pulse_starts < dur - int(sr * 0.1)]
        
        for start in pulse_starts:
            pulse_dur = min(int(sr * 0.08), dur - start)  # 80ms pulses
            end = start + pulse_dur
            if end <= dur:
                pulses[start:end] = np.hanning(pulse_dur)
        
        base = glottal * formant1 * pulses
        x = _apply_intensity(base, intensity)
        x = _peak_normalize(x, _peak_for_intensity(intensity))
        
    elif kind == "sniff":
        # Short, bright
        env = np.zeros(dur)
        attack = int(dur * 0.2)
        env[:attack] = np.linspace(0, 1, attack)
        env[attack:] = np.linspace(1, 0, dur - attack)
        noise = rng.standard_normal(dur)
        noise = _lowpass(noise, sr, 6000)  # Keep bright
        base = noise * env
        x = _apply_intensity(base, 0.5 + 0.5 * intensity)
        x = _peak_normalize(x, _peak_for_intensity(intensity))
        
    elif kind == "throat_clear":
        # Glottal pulse + noise
        env = np.zeros(dur)
        pulse_dur = min(int(sr * 0.15), dur)
        env[:pulse_dur] = 0.5 * (1 - np.cos(2 * np.pi * np.arange(pulse_dur) / pulse_dur))
        env[pulse_dur:] = np.exp(-8 * np.linspace(0, 1, dur - pulse_dur))
        glottal = 0.5 * (1 - np.cos(2 * np.pi * 130 * t))
        noise = rng.standard_normal(dur) * 0.3
        base = glottal * env * 0.7 + noise
        x = _apply_intensity(base, intensity)
        x = _peak_normalize(x, _peak_for_intensity(intensity))
    
    return x

def plan_for(sentence, state, params, seed):
    rng = _rng(seed)
    plan = []
    if not sentence or not params:
        return plan
    
    # Zero probabilities must give empty plan
    breath_prob = params.get("breath_prob", 0.0)
    hmm_prob = params.get("hmm_prob", 0.0)
    laugh_prob = params.get("laugh_prob", 0.0)
    
    if breath_prob == 0 and hmm_prob == 0 and laugh_prob == 0:
        return []
    
    words = sentence.split()
    n_words = max(1, len(words))
    sentence_len_chars = len(sentence)
    
    emotion = state.get("emotion", "neutral")
    arousal = state.get("arousal", 0.5)
    valence = state.get("valence", 0.0)
    
    # Shout never gets hmm or sigh
    if emotion == "shout":
        hmm_prob = 0.0
    
    # Long sentences breathe more often: p = breath_prob * min(1, len(sentence)/80)
    effective_breath_prob = breath_prob * min(1.0, sentence_len_chars / 80.0)
    
    # Use pre-generated randoms for deterministic planning
    rand_vals = rng.random(10)
    idx = 0
    
    # Breath planning - probability scales with sentence length
    if idx < len(rand_vals) and rand_vals[idx] < effective_breath_prob:
        # Place breath: at start for short sentences, inside for longer
        if n_words <= 3:
            plan.append({"kind": "breath_in", "where": "before", "at_char": 0})
        else:
            # Place at roughly 1/3 into the sentence
            char_pos = int(sentence_len_chars / 3)
            plan.append({"kind": "breath_in", "where": "inside", "at_char": char_pos})
    idx += 1
    
    # Hmm at beginning (before speech)
    if idx < len(rand_vals) and rand_vals[idx] < hmm_prob:
        plan.append({"kind": "hmm", "where": "before", "at_char": 0})
    idx += 1
    
    # Laugh at end (after speech)
    if idx < len(rand_vals) and rand_vals[idx] < laugh_prob:
        plan.append({"kind": "laugh", "where": "after", "at_char": None})
    idx += 1
    
    # Occasional sniff before
    if idx < len(rand_vals) and rand_vals[idx] < 0.05:
        plan.append({"kind": "sniff", "where": "before", "at_char": 0})
    idx += 1
    
    # Occasional throat_clear inside
    if idx < len(rand_vals) and rand_vals[idx] < 0.03 and n_words > 3:
        char_pos = int(sentence_len_chars * 0.3)
        plan.append({"kind": "throat_clear", "where": "inside", "at_char": char_pos})
    
    return plan

def mix_in(speech, sr, plan, seed):
    if not plan:
        return speech.astype(np.float64)
    
    rng = _rng(seed)
    result = speech.astype(np.float64).copy()
    max_peak = 0.85
    
    for i, item in enumerate(plan):
        kind = item["kind"]
        where = item["where"]
        # Use different seed for each sound to get variation
        sound_seed = seed + 1000 * i + hash(kind) % 10000
        sound = render(kind, sr, sound_seed, 0.6)
        
        if where == "before":
            result = np.concatenate([sound, result])
        elif where == "after":
            result = np.concatenate([result, sound])
        elif where == "inside":
            idx = min(item.get("at_char", 0) * sr // 15, len(result))
            result = np.concatenate([result[:idx], sound, result[idx:]])
    
    p = np.abs(result).max()
    if p > max_peak:
        result = result * (max_peak / p)
    
    return result.astype(np.float64)
