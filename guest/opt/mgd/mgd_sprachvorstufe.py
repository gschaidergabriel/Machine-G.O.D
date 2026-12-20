#!/usr/bin/env python3
"""mgd_sprachvorstufe: the TEXT side of the voice mode pre-stage. On the host the voice mode (gespraechsmodus.py, frei_gespraech.py, voice_retrieval.py) is hardware work (microphone, speech recognition, speaker, speech
synthesis) plus a thin text layer around it. The hardware stays on the host (or in the voice unit); this module is the text layer, usable in the guest on whatever text arrives from the host bridge:
  normalisiere(utt)       wake word ('hey frankenstein') and filler sounds out, end command ('ok das reicht', 'beende das gespraech') recognised, short utterance (< 4 words) flagged
  kontext_fuer(utt, f)    memory hits for a spoken question with a HARD time budget (a thread; late = nothing) and no retrieval for short utterances (host rule: < 4 words)
  sprechbar(text)         what can be spoken: no code, no markdown, links as 'Link', at most N sentences / characters
  saetze(chunks)          sentence streaming: complete sentences out of a stream of text deltas (numbers like 3.5 and abbreviations like z.B. are not boundaries), so a speaker can start before the model is done
  vorbereiten(utt, f)     ONE short line `SPRACHE ...` for the evaluation text when the turn was spoken (the answer must be short and speakable) plus the context
No model, no network, no audio library. Spec: docs/umzug/weitere-vorstufen.md. Tests: test_mgd_sprachvorstufe.py."""
import re, threading
import mgd_rueckgriff as RG

WAKE = re.compile(r"^\s*(?:hey|hallo|he)[ ,]+frankenstein\b[ ,.!:;-]*", re.I)
ENDE = re.compile(r"\b(?:ok(?:ay)?[ ,]+das reicht|das reicht(?: jetzt)?|beende\w*(?: bitte)?(?: das| den)? gespr\w+|gespr\w+ beenden|tschuess frankenstein)\b", re.I)
FUELLER = re.compile(r"\b(?:ae+h+m*|äh+m*|ehm+|hm+|mhm+)\b[ ,.]*", re.I)
MIN_WORDS, SAETZE_MAX, CHARS_MAX = 4, 3, 320


def normalisiere(utt):
    """-> {'text','wake','ende','kurz'}"""
    t = str(utt or "").strip()
    wake = bool(WAKE.match(t))
    t = WAKE.sub("", t)
    ende = bool(ENDE.search(t))
    t = re.sub(r"\s+", " ", FUELLER.sub("", t)).strip(" ,")
    return {"text": t, "wake": wake, "ende": ende, "kurz": len(t.split()) < MIN_WORDS}


def kontext_fuer(utt, retrieve, budget_ms=400):
    """memory hits for a spoken question as a KONTEXT line ('' for a short utterance, a late or failing source); retrieve(text) -> [{'id','text'}]"""
    n = normalisiere(utt)
    if n["kurz"] or n["ende"]:
        return ""
    box = {}

    def work():
        try:
            box["v"] = retrieve(n["text"])
        except Exception:                               # noqa: BLE001
            pass
    t = threading.Thread(target=work, daemon=True)
    t.start()
    t.join(max(0.0, budget_ms) / 1000.0)
    if t.is_alive() or not box.get("v"):
        return ""
    return RG.waehle(n["text"], box["v"], k=2)["line"]


def _boundary(buf):
    """index just after the first sentence end in buf, or -1: a period inside a number (3.5) or an abbreviation (z.B.) is no boundary; the last character of the buffer is not enough (a number may continue)"""
    for m in re.finditer(r"[.!?]+(?=\s)", buf):
        i = m.start()
        before = buf[max(0, i - 3):i + 1]
        if buf[m.start()] == "." and (re.search(r"\b\w\.$", before) or re.search(r"\b(?:z\.b|d\.h|u\.a|bzw|ca|usw|etc|nr)\.$", buf[:i + 1].lower())):
            continue
        return m.end()
    return -1


def saetze(chunks):
    """complete sentences from a stream of text deltas; the rest at the end of the stream comes out as the last sentence"""
    buf = ""
    for ch in chunks:
        buf += str(ch or "")
        while True:
            i = _boundary(buf)
            if i < 0:
                break
            s, buf = buf[:i].strip(), buf[i:].lstrip()
            if s:
                yield s
    if buf.strip():
        yield buf.strip()


def sprechbar(text, max_saetze=SAETZE_MAX, max_chars=CHARS_MAX):
    """a short, speakable version: code blocks become 'Code ausgelassen.', links 'Link', markdown signs out, at most max_saetze sentences and max_chars characters"""
    t = str(text or "")
    if not t.strip():
        return ""
    t = re.sub(r"```.*?```", " Code ausgelassen. ", t, flags=re.S)
    t = re.sub(r"https?://\S+", "Link", t)
    t = re.sub(r"`([^`]*)`", r"\1", t)
    t = re.sub(r"^\s{0,3}(?:#{1,6}|[-*+]|\d+[.)])\s+", "", t, flags=re.M)
    t = re.sub(r"[*_#>|]+", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    out = list(saetze(iter([t + " "])))[:max_saetze]
    s = " ".join(out)
    if len(s) > max_chars:
        cut = s[:max_chars]
        s = cut[:cut.rfind(" ")] if " " in cut and not cut.endswith((".", "!", "?")) else cut
        s = s[:max_chars]
    return s


def vorbereiten(utt, retrieve=None, budget_ms=400):
    """-> {'wake','ende','line'}; line is '' for an empty utterance"""
    n = normalisiere(utt)
    if not n["text"]:
        return {"wake": n["wake"], "ende": n["ende"], "line": ""}
    if n["ende"]:
        return {"wake": n["wake"], "ende": True, "line": "SPRACHE Beenden-Wunsch erkannt: Gespraech beenden, kurz verabschieden"}
    ctx = kontext_fuer(n["text"], retrieve, budget_ms) if retrieve else ""
    line = "SPRACHE gesprochen: Antwort kurz und sprechbar (max %d Saetze, keine Listen, kein Code)" % SAETZE_MAX
    return {"wake": n["wake"], "ende": False, "line": (line + (" | " + ctx if ctx else ""))[:400]}
