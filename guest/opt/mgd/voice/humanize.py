"""Human-sounding delivery on top of any TTS: spoken-style wording, clause-wise rendering with uneven pauses and rate, breaths at clause boundaries.
Pure functions, no models: `synth(clause, length_scale) -> float32 array` is passed in (Piper or the own voice), so this is testable without audio hardware.
What it does NOT do: it does not turn a Piper voice into a person. It only removes the uniform robotic rhythm (same pause after every sentence, no breath, one speed).
"""
import re

import numpy as np

import nonverbal

PAUSE = {",": 0.16, ";": 0.26, ":": 0.26, "—": 0.22, "-": 0.18, ".": 0.42, "!": 0.40, "?": 0.46, "…": 0.60}
ABBR = [(r"\bz\.\s?B\.", "zum Beispiel"), (r"\busw\.", "und so weiter"), (r"\bbzw\.", "beziehungsweise"), (r"\bca\.", "circa"),
        (r"\bd\.\s?h\.", "das heißt"), (r"\bu\.\s?a\.", "unter anderem"), (r"\bz\.\s?T\.", "zum Teil"), (r"\bevtl\.", "eventuell")]
BREATH_AFTER_S = 4.5   # a person breathes after about this much continuous speech


DE_WORDS = set("der die das und ist nicht ich du er sie es wir ihr ein eine einen mit für auf den dem des von zu im in am wie was wer wo warum weil aber oder auch noch schon sehr gut ja nein bitte danke hallo mir mich dir dich sich kann habe bin hast hat sind war wird kein keine mal nur dann wenn dass".split())
EN_WORDS = set("the and is are was were not i you he she it we they a an with for on of to in at how what who where why because but or also still very good yes no please thanks hello me my your can have has am do does did will would should that this there then if just about so".split())


def detect_lang(text):
    """'en' or 'de' by stop-word count (ties and no signal -> 'de', the owner's main language); umlauts and ß count for German."""
    w = re.findall(r"[a-zäöüß]+", (text or "").lower())
    de = sum(x in DE_WORDS for x in w) + 2 * sum(any(c in x for c in "äöüß") for x in w)
    en = sum(x in EN_WORDS for x in w)
    return "en" if en > de else "de"


def speakable(text):
    """Spoken-style wording: markdown, URLs, list markers, brackets and emoji are never read aloud; abbreviations are spelled out; long sentences are cut at a conjunction."""
    s = text or ""
    s = re.sub(r"https?://\S+|www\.\S+", "", s)
    s = re.sub(r"```.*?```", " ", s, flags=re.S)
    s = re.sub(r"\*urp\*", " Ürp. ", s, flags=re.I)
    s = re.sub(r"[*_#`~>|]+", "", s)
    s = re.sub(r"^\s*(?:[-•]|\d+[.)])\s+", "", s, flags=re.M)
    s = re.sub(r"\([^)]*\)|\[[^\]]*\]", "", s)
    s = re.sub(r"[\U0001F300-\U0001FAFF☀-➿]", "", s)
    for pat, rep in ABBR:
        s = re.sub(pat, rep, s)
    s = re.sub(r"\s*\n+\s*", ". ", s)
    s = re.sub(r"\s+([,;:.!?])", r"\1", s)
    s = re.sub(r"[,;:]+\s*([.!?])", r"\1", s)
    s = re.sub(r"\.\s*\.", ".", s)
    s = re.sub(r"\s+", " ", s).strip()
    out = []
    for sent in re.split(r"(?<=[.!?])\s+", s):
        if len(sent) > 130:   # too long to say in one breath: cut at the first ", und/aber/weil/denn/doch" after the first third
            m = re.search(r",\s+(?:und|aber|weil|denn|doch|sondern)\s", sent[len(sent) // 3:])
            if m:
                cut = len(sent) // 3 + m.start()
                sent = sent[:cut] + ". " + sent[cut + 1:].strip()
        out.append(sent)
    return " ".join(out).strip()


def clauses(sentence):
    """[(clause_text, punctuation_that_ended_it)] — commas, semicolons, colons and dashes end a clause; the last one carries the sentence end."""
    parts = re.findall(r"[^,;:—]+[,;:—]?", sentence.strip())
    out = []
    for p in parts:
        p = p.strip()
        if not p:
            continue
        end = re.search(r"[.!?…]+$", p)
        out.append((p.rstrip(",;:—").strip() or p, p[-1] if p[-1] in ",;:—" else (end.group(0)[-1] if end else ".")))
    if len(out) > 1 and len(out[0][0]) < 6:   # "Ja, ..." stays one clause (a one-word clause then a pause sounds like stuttering)
        out[1] = (out[0][0] + ", " + out[1][0], out[1][1])
        out.pop(0)
    return out


def breath(sr, rng, strength=0.3):
    """A short inhale, trimmed to the audible part, different every time."""
    x = np.asarray(nonverbal.render("breath_in", sr, int(rng.integers(1, 1 << 30)), 0.5), dtype=np.float32)
    idx = np.where(np.abs(x) > 0.1 * max(1e-9, float(np.abs(x).max())))[0]
    if len(idx):
        x = x[idx[0]:idx[-1] + 1]
    return (x * strength / max(1e-9, float(np.abs(x).max()))).astype(np.float32)


def render(text, synth, sr, seed=0, breaths=True, jitter=0.25, rate=1.0, pause_scale=1.0, breath_after=1.0):
    """Whole reply as one array: each clause synthesized on its own with a slightly different speed, the pause after it depends on its punctuation (+/- jitter),
    a breath after longer stretches of speech. Returns (audio, info) where info lists what was inserted (for tests and the audit trail)."""
    rng = np.random.default_rng(seed)
    parts, info, since_breath = [], [], 0.0
    sents = [s for s in re.split(r"(?<=[.!?…])\s+", speakable(text)) if s.strip()]
    for si, sent in enumerate(sents):
        cl = clauses(sent)
        for ci, (c, p) in enumerate(cl):
            ls = float(np.clip(1.0 + rng.normal(0, 0.04) + (0.05 if p == "?" else 0.0), 0.88, 1.15)) * rate   # rate wobble; a question is a little slower at the end
            x = np.asarray(synth(c, ls), dtype=np.float32)
            dur = len(x) / sr
            if breaths and since_breath + dur > BREATH_AFTER_S * breath_after and (ci > 0 or si > 0):
                b = breath(sr, rng)
                parts += [b, np.zeros(int(sr * 0.05), np.float32)]
                info.append(("breath", si, ci))
                since_breath = 0.0
            parts.append(x)
            since_breath += dur
            last = ci == len(cl) - 1 and si == len(sents) - 1
            if not last:
                pause = PAUSE.get(p, 0.2) * pause_scale * float(np.clip(1.0 + rng.normal(0, jitter), 0.6, 1.5))
                parts.append(np.zeros(int(sr * pause), np.float32))
                info.append(("pause", round(pause, 2)))
    audio = np.concatenate(parts) if parts else np.zeros(1, np.float32)
    return audio, info
