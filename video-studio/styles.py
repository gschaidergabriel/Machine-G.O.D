# Style presets: voice, FX chain, music bed, caption look. Lessons from VIDEO_GUIDE.md.
FX_BASE = "highpass=f=90,acompressor=threshold=-22dB:ratio=2.5:attack=6:release=100,loudnorm=I=-16:TP=-1.5:LRA=9"
STYLES = {
  "interdimensional": dict(label="Interdimensional cable (dark, VHS, glitch, absurd)", voice="am_puck", speed=1.08,
      fx="aresample=44100,rubberband=pitch=1.2:formant=shifted:pitchq=quality,vibrato=f=5.5:d=0.07,highpass=f=110,equalizer=f=3000:t=q:w=1.4:g=2,acompressor=threshold=-22dB:ratio=2.5:attack=6:release=100,loudnorm=I=-16:TP=-1.5:LRA=9",
      chord=[110, 164.8, 220, 261.6], wobble=0.35, music_db=-24, cap=("JetBrains Mono", "&H00FFFFFF", "&H0000FF66", 34),
      tone="dark, absurd, meta, dystopian humour, short punchy lines, callbacks, a cold open hook in the first beat"),
  "explainer": dict(label="Clean explainer (light, calm, clear)", voice="af_heart", speed=1.0, fx="aresample=44100," + FX_BASE,
      chord=[196, 246.9, 293.7, 392], wobble=0.1, music_db=-28, cap=("Inter", "&H00202020", "&H00FF8A00", 32),
      tone="calm, clear, friendly, one idea per beat, concrete numbers, no jokes unless asked"),
  "noir": dict(label="Noir documentary (black and white, grain, serious)", voice="bm_george", speed=0.95,
      fx="aresample=44100,equalizer=f=180:t=q:w=1:g=3,aecho=0.8:0.4:40:0.15," + FX_BASE,
      chord=[73.4, 110, 146.8, 174.6], wobble=0.2, music_db=-25, cap=("Inter", "&H00F0F0F0", "&H00FFFFFF", 32),
      tone="slow, serious, documentary voice, rhetorical questions, a reveal at the end"),
  "trailer": dict(label="Hype trailer (black/red, huge type, fast cuts)", voice="am_onyx", speed=0.95,
      fx="aresample=44100,rubberband=pitch=0.85:formant=shifted:pitchq=quality,lowpass=f=6000," + FX_BASE,
      chord=[55, 82.4, 110, 164.8], wobble=0.5, music_db=-22, cap=("Anton", "&H00FFFFFF", "&H000000FF", 40),
      tone="epic movie trailer: 'In a world...', very short lines, rising tension, a final title card"),
}
VOICES = "af_heart,af_bella,af_nicole,af_sky,am_adam,am_echo,am_eric,am_liam,am_michael,am_onyx,am_puck,bf_emma,bf_isabella,bm_daniel,bm_fable,bm_george,bm_lewis".split(",")
KINDS = ["title", "bullets", "stat", "quote", "glitch"]
