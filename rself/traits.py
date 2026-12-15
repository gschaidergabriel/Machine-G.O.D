"""Per-person trait scores: gender (from f0), language, dialect. Python+numpy only, no new deps."""
import numpy as np
import time
from . import common

# German dialect markers
GERMAN_DIALECTS = {
    "bavarian": ["servus", "griaß", "griass", "pfiat", "bussi", "oida", "zefix", "des passt", "des is", "wos", " guad", "mia san", "schau", "bazi", "deppad", "fesch", "grantig", "hawara", "madl", "buam", "weisst", "gfreit", "schmarrn", "wurscht", "schleich di"],
    "austrian": ["grüß gott", "bussi", "pfiat di", "oida", "leiwand", "schau ma", "passt scho", "des is fein", "wuascht", "schmäh", "gschwind", "heuer", "jänner", "feber", "marillen", "paradeiser", "erdäpfel", "faschiertes", "schlagobers", "topfen", "palatschinken"],
    "swabian": ["grüß gott", "mugg", "schaffe", "häusle", "gschell", "däg", "net", "des isch", "i han", "du bisch", "mr machad", "kehra", "putza", "schaffe", "schaffa", "hoi", "noi", "jo", "gell", "schätzele", "buebe", "meidle"],
    "low_german": ["moin", "moin moin", "wat", "dat", "mien", "dien", "snacken", "klönen", "lüppt", "schnack", "proppen", "büdel", "köter", "plietsch", "tüddel", "mors", "düvel", "lütt", "groot", "lütten"],
    "swiss": ["grüezi", "guete", "merci villmal", "chuchichäschtli", "zmorge", "znacht", "zmittag", "velo", "trottinett", "glace", "parkieren", "billett", "perron", "spital", "aktion", "angebot", "gratuliere", "en guete", "hüt", "hütt"],
    "standard": ["guten tag", "auf wiedersehen", "bitte schön", "danke schön", "entschuldigung", "kein problem", "natürlich", "selbstverständlich", "verstanden", "einverstanden"],
}

# English dialect markers
ENGLISH_DIALECTS = {
    "british": ["colour", "favour", "honour", "neighbour", "centre", "theatre", "metre", "litre", "defence", "licence", "organise", "realise", "analyse", "behaviour", "programme", "catalogue", "dialogue", "analogue", "cheque", "tyre", "kerb", "pavement", "lorry", "lift", "flat", "biscuit", "crisps", "chips", "holiday", "autumn", "mobile", "postcode", "maths", "sport"],
    "american": ["color", "favor", "honor", "neighbor", "center", "theater", "meter", "liter", "defense", "license", "organize", "realize", "analyze", "behavior", "program", "catalog", "dialog", "analog", "check", "tire", "curb", "sidewalk", "truck", "elevator", "apartment", "cookie", "chips", "fries", "vacation", "fall", "cell", "zip code", "math", "sports"],
    "australian": ["colour", "favour", "honour", "centre", "theatre", "metre", "litre", "defence", "licence", "organise", "realise", "analyse", "mate", "arvo", "brekkie", "barbie", "bikkie", "chook", "cossie", "esky", "mozzie", "servo", "thongs", "ute", "woop woop", "fair dinkum", "no worries", "sheila", "bloke"],
}


def add(person_id, trait, value, score, source, evid=None):
    """Insert a trait row."""
    c = common.db()
    try:
        t = common.now()
        ev = evid if isinstance(evid, (str, type(None))) else str(evid)
        c.execute("INSERT INTO trait(person_id, trait, value, score, ts, source, evid) VALUES(?,?,?,?,?,?,?)",
                  (person_id, trait, value, float(score), t, source, ev))
        c.commit()
    finally:
        c.close()


def _autocorr_f0(pcm, fs=16000, fmin=60, fmax=300):
    """Estimate fundamental frequency via autocorrelation on voiced frames.
    Returns array of f0 estimates (Hz) for voiced frames, or empty array."""
    # Frame parameters
    frame_len = int(0.03 * fs)  # 30ms
    hop = int(0.01 * fs)        # 10ms
    n_frames = (len(pcm) - frame_len) // hop + 1
    if n_frames <= 0:
        return np.array([])

    f0s = []
    for i in range(n_frames):
        frame = pcm[i * hop:i * hop + frame_len]
        # Simple energy-based voicing detection
        energy = np.sum(frame ** 2)
        if energy < 1e-6:
            continue
        # Zero-crossing rate as additional voiced/unvoiced cue
        zcr = np.sum(np.diff(np.sign(frame)) != 0) / len(frame)
        if zcr > 0.3:  # likely unvoiced
            continue
        # Autocorrelation
        corr = np.correlate(frame, frame, mode='full')
        corr = corr[len(corr)//2:]
        # Search range in samples
        min_lag = int(fs / fmax)
        max_lag = int(fs / fmin)
        if max_lag >= len(corr):
            max_lag = len(corr) - 1
        if min_lag >= max_lag:
            continue
        peak_lag = np.argmax(corr[min_lag:max_lag]) + min_lag
        if peak_lag > 0:
            f0 = fs / peak_lag
            if fmin <= f0 <= fmax:
                f0s.append(f0)

    return np.array(f0s)


def f0_gender(pcm16k):
    """Return {'female': s, 'male': s} convenience scores from median f0.
    Male median ~85-155Hz, female ~165-255Hz. Overlap = both moderate, never >0.85.
    Empty dict if <1s voiced audio."""
    if len(pcm16k) < 16000:  # less than 1 second
        return {}
    f0s = _autocorr_f0(pcm16k)
    if len(f0s) < 10:  # need enough voiced frames (~0.1s worth at 10ms hop)
        return {}
    median_f0 = float(np.median(f0s))

    # Score functions: triangular peaks, overlap region gives both moderate
    # Male peak at 120Hz (85-155), female peak at 210Hz (165-255)
    def male_score(f0):
        if f0 <= 85 or f0 >= 155:
            return 0.0
        elif f0 <= 120:
            return (f0 - 85) / (120 - 85) * 0.85
        else:
            return (155 - f0) / (155 - 120) * 0.85

    def female_score(f0):
        if f0 <= 165 or f0 >= 255:
            return 0.0
        elif f0 <= 210:
            return (f0 - 165) / (210 - 165) * 0.85
        else:
            return (255 - f0) / (255 - 210) * 0.85

    return {"male": male_score(median_f0), "female": female_score(median_f0)}


def lang_scores(lang_code, conf):
    """Return {lang_code: conf} for the detected language."""
    if not lang_code:
        return {}
    return {lang_code: float(conf)}


def dialect_scores(text, lang):
    """Lexical marker lists for dialects. Returns weak scores capped at 0.4.
    Empty dict if no marker hit."""
    if not text:
        return {}
    text_lower = text.lower()
    dialects = GERMAN_DIALECTS if lang == "de" else ENGLISH_DIALECTS if lang == "en" else {}
    scores = {}
    for dialect, markers in dialects.items():
        hits = sum(1 for m in markers if m in text_lower)
        if hits > 0:
            # Weak score: sqrt(hits) * 0.1, capped at 0.4
            scores[dialect] = min(0.4, 0.1 * np.sqrt(hits))
    return scores


def summary(person_id):
    """Per trait: list of (value, mean_score, n, posterior) sorted desc by posterior.
    Posterior = mean * (1 - 1/(1+n)). Plus 'sharpness' = top - second per trait."""
    c = common.db()
    try:
        rows = c.execute("SELECT trait, value, score FROM trait WHERE person_id=? ORDER BY trait, value", (person_id,)).fetchall()
    finally:
        c.close()

    from collections import defaultdict
    grouped = defaultdict(lambda: defaultdict(list))
    for trait, value, score in rows:
        grouped[trait][value].append(score)

    result = {}
    for trait, values in grouped.items():
        trait_list = []
        for value, scores in values.items():
            n = len(scores)
            mean_score = float(np.mean(scores))
            posterior = mean_score * (1.0 - 1.0 / (1.0 + n))
            trait_list.append((value, mean_score, n, posterior))
        # Sort by posterior descending
        trait_list.sort(key=lambda x: x[3], reverse=True)
        # Compute sharpness
        sharpness = 0.0
        if len(trait_list) >= 2:
            sharpness = trait_list[0][3] - trait_list[1][3]
        elif len(trait_list) == 1:
            sharpness = trait_list[0][3]
        result[trait] = {"values": trait_list, "sharpness": sharpness}
    return result


def origin_hint(person_id):
    """Region values from dialect scores only, flagged 'tentative-weak'."""
    c = common.db()
    try:
        rows = c.execute("SELECT value, score FROM trait WHERE person_id=? AND trait='dialect'", (person_id,)).fetchall()
    finally:
        c.close()

    if not rows:
        return {}

    # Group by dialect value
    from collections import defaultdict
    grouped = defaultdict(list)
    for value, score in rows:
        grouped[value].append(score)

    result = {}
    for value, scores in grouped.items():
        n = len(scores)
        mean_score = float(np.mean(scores))
        posterior = mean_score * (1.0 - 1.0 / (1.0 + n))
        result[value] = {"mean": mean_score, "n": n, "posterior": posterior, "flag": "tentative-weak"}

    # Sort by posterior descending
    result = dict(sorted(result.items(), key=lambda x: x[1]["posterior"], reverse=True))
    return result
