"""Generated, licence-free film soundscape: ambience beds and cinematic stingers (ffmpeg lavfi only)."""
import re, subprocess

SR = 44100

def _ff(*a):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *a], check=True)

def _noise(color, d, filt="", vol=1.0):
    return f"anoisesrc=c={color}:a=1:d={d}:r={SR}" + (f",{filt}" if filt else "") + f",volume={vol}"

def _tone(f, d, filt="", vol=1.0):
    return f"sine=f={f}:d={d}:r={SR}" + (f",{filt}" if filt else "") + f",volume={vol}"

def _expr(e, d, filt="", vol=1.0):
    return f"aevalsrc='{e}':d={d}:s={SR}" + (f",{filt}" if filt else "") + f",volume={vol}"

def _trem(f, depth): return f"tremolo=f={f}:d={depth}"

# each bed: function(d) -> list of lavfi layer strings
AMBIENCE = {
    "rain":    lambda d: [_noise("white", d, "highpass=f=1500,lowpass=f=9000," + _trem(11, 0.3), 0.5), _noise("pink", d, "bandpass=f=4000:w=3000", 0.5)],
    "wind":    lambda d: [_noise("brown", d, "lowpass=f=500," + _trem(0.15, 0.6), 1.0), _noise("pink", d, "bandpass=f=300:w=200," + _trem(0.3, 0.5), 0.5)],
    "city":    lambda d: [_noise("brown", d, "lowpass=f=300", 1.0), _noise("pink", d, "bandpass=f=800:w=600", 0.15), _tone(120, d, "", 0.08), _tone(392, d, _trem(0.2, 1.0), 0.02)],
    "space":   lambda d: [_tone(55, d, "", 0.5), _tone(55.4, d, "", 0.5), _tone(110, d, _trem(0.1, 0.8), 0.2), _noise("pink", d, "lowpass=f=200", 0.2)],
    "forest":  lambda d: [_noise("pink", d, "highpass=f=2000,lowpass=f=6000," + _trem(0.2, 0.5), 0.3),
                          _expr("0.15*sin(2*PI*(3000+800*sin(2*PI*6*t))*t)*gt(sin(2*PI*0.7*t),0.9)", d)],
    "ocean":   lambda d: [_noise("brown", d, "lowpass=f=800," + _trem(0.1, 0.9), 1.0), _noise("white", d, "highpass=f=3000,lowpass=f=8000," + _trem(0.1, 0.9), 0.08)],
    "fire":    lambda d: [_expr("random(0)*gt(random(1),0.97)", d, "highpass=f=1500", 0.8), _noise("brown", d, "lowpass=f=400", 0.6)],
    "cave":    lambda d: [_noise("pink", d, "lowpass=f=300", 0.8), _tone(80, d, "", 0.1), _expr("sin(2*PI*1800*t)*exp(-40*mod(t,2.3))", d, "aecho=0.8:0.8:700:0.4", 0.3)],
    "crowd":   lambda d: [_noise("pink", d, "bandpass=f=600:w=500," + _trem(5, 0.5), 1.0), _noise("pink", d, "bandpass=f=1200:w=800," + _trem(3.3, 0.4), 0.6)],
    "desert":  lambda d: [_noise("brown", d, "lowpass=f=400," + _trem(0.1, 0.7), 1.0), _noise("white", d, "highpass=f=4000," + _trem(0.2, 0.5), 0.02), _tone(110, d, "", 0.05)],
    "tension": lambda d: [_tone(49, d, "", 0.5), _tone(49.7, d, "", 0.5), _tone(73.5, d, _trem(0.5, 0.8), 0.25),
                          _expr(f"0.1*sin(2*PI*(300+(t/{d})*600)*t)", d, _trem(4, 0.6))],
}

def _stat(path, key):
    r = subprocess.run(["ffmpeg", "-i", path, "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True).stderr
    return float(re.findall(key + r": (-?[\d.]+)", r)[-1])

def _fit(src, out, mean_db=None, peak_db=-3.0):
    """gain so mean volume is mean_db (if given) else peak is peak_db; never clips above -1 dB peak."""
    m, pk = _stat(src, "mean_volume"), _stat(src, "max_volume")
    gain = (mean_db - m) if mean_db is not None else (peak_db - pk)
    gain = min(gain, -1.0 - pk)
    _ff("-i", src, "-af", f"volume={gain:.2f}dB", "-ac", "1", "-ar", str(SR), out)

def render_ambience(name, dur, out, mean_db=-26.0):
    layers = AMBIENCE[name](f"{dur:.3f}")
    args = [x for l in layers for x in ("-f", "lavfi", "-i", l)]
    fl = "".join(f"[{i}:a]aformat=sample_rates={SR}:channel_layouts=mono[a{i}];" for i in range(len(layers)))
    fl += "".join(f"[a{i}]" for i in range(len(layers))) + f"amix=inputs={len(layers)}:normalize=0,apad,atrim=0:{dur:.3f}[o]"
    tmp = out + ".raw.wav"
    _ff(*args, "-filter_complex", fl, "-map", "[o]", tmp)
    _fit(tmp, out, mean_db=mean_db)
    import os; os.remove(tmp)

CINEMA_SFX = {
    "impact":         ("0.8*sin(2*PI*50*t)*exp(-4*t)+0.4*(random(0)-0.5)*exp(-30*t)", 1.5, ""),
    "boom":           ("0.9*sin(2*PI*(40+30*exp(-3*t))*t)*exp(-1.2*t)", 3.0, "lowpass=f=200"),
    "braam":          ("(sin(2*PI*55*t)+0.7*sin(2*PI*110*t)+0.5*sin(2*PI*165*t)+0.4*sin(2*PI*220*t)+0.3*sin(2*PI*275*t))*(1-exp(-8*t))*exp(-0.6*t)", 3.5, "lowpass=f=1200,aecho=0.8:0.7:90:0.3"),
    "swell":          ("random(0)-0.5", 4.0, "lowpass=f=2500,highpass=f=200,afade=t=in:d=3.6,afade=t=out:st=3.7:d=0.3"),
    "stinger":        ("(sin(2*PI*880*t)+sin(2*PI*1318*t)+0.6*sin(2*PI*1760*t))*exp(-3*t)", 1.8, "tremolo=f=7:d=0.3"),
    "subdrop":        ("sin(2*PI*(30*t+60*(1-exp(-t))))*exp(-1.1*t)", 2.5, ""),
    "reverse_cymbal": ("random(0)-0.5", 2.5, "highpass=f=3000,afade=t=in:d=2.4,afade=t=out:st=2.45:d=0.05"),
    "tick":           ("sin(2*PI*1500*t)*exp(-80*mod(t,1))", 3.0, ""),
    "heartbeat":      ("exp(-30*mod(t,1))*sin(2*PI*50*t)+0.6*exp(-30*mod(t+0.7,1))*sin(2*PI*60*t)", 3.0, "lowpass=f=300"),
    "glass":          ("(sin(2*PI*3520*t)+0.8*sin(2*PI*4700*t)+0.6*sin(2*PI*5300*t))*exp(-6*t)", 1.5, "aecho=0.7:0.6:60:0.3"),
}

def render_sfx(name, out):
    e, d, f = CINEMA_SFX[name]
    tmp = out + ".raw.wav"
    _ff("-f", "lavfi", "-i", f"aevalsrc='{e}':d={d}:s={SR}" + (f",{f}" if f else ""), "-ac", "1", tmp)
    _fit(tmp, out, peak_db=-3.0)
    import os; os.remove(tmp)
