"""Okulus organ: fuses sight and hearing, posts single events to the global workspace."""
import time
from . import gwt

# per-channel latest features
_ST = {"sehen": {}, "hoeren": {}}


def einspeisen(c, kanal, merkmale, jetzt=None):
    """Store features per channel; thalamus decides whether to post a fused Okulus event."""
    jetzt = jetzt or time.time()
    _ST[kanal] = merkmale

    # need both channels (hoeren may be empty dict initially)
    sight = _ST.get("sehen", {})
    hearing = _ST.get("hoeren", {})

    # determine anlass and salience
    anlass = None
    sal = 0.0

    # check for changes
    prev_sight = _ST.get("prev_sehen", {})
    prev_hearing = _ST.get("prev_hoeren", {})

    if kanal == "sehen":
        # first input of the pair -> post with sal 0.5
        if not prev_sight:
            anlass = "geraete"
            sal = 0.5
        else:
            # personen count change
            if sight.get("personen", 0) != prev_sight.get("personen", 0):
                anlass = "person"
                sal = 0.8
            # schirme/kameras count change
            elif sight.get("schirme", 0) != prev_sight.get("schirme", 0) or sight.get("kameras", 0) != prev_sight.get("kameras", 0):
                anlass = "geraete"
                sal = 0.5
            # changes only in ruhig/alter_s/stale are silent
        _ST["prev_sehen"] = dict(sight)
    elif kanal == "hoeren":
        if not prev_hearing:
            anlass = "status"
            sal = 0.5
        else:
            # sprache flips to True
            if hearing.get("sprache") is True and prev_hearing.get("sprache") is not True:
                anlass = "sprache"
                sal = 0.8
            # dbfs rises >= 15
            elif hearing.get("dbfs") is not None and prev_hearing.get("dbfs") is not None:
                if hearing["dbfs"] - prev_hearing["dbfs"] >= 15:
                    anlass = "laut"
                    sal = 0.75
            # kann_hoeren/status change
            elif hearing.get("kann_hoeren") != prev_hearing.get("kann_hoeren") or hearing.get("status") != prev_hearing.get("status"):
                anlass = "status"
                sal = 0.5
        _ST["prev_hoeren"] = dict(hearing)

    if anlass is None and jetzt - _ST.get("last_post", 0) >= 300:
        anlass, sal = "herzschlag", 0.3                 # an unchanged scene is repeated every 5 min: a starved event is not lost
    if anlass is not None:
        _ST["last_post"] = jetzt
        # post ONE fused event with latest of both channels
        payload = {
            "status": sight.get("status", "aus"),
            "schirme": sight.get("schirme", 0),
            "kameras": sight.get("kameras", 0),
            "personen": sight.get("personen", 0),
            "ruhig": sight.get("ruhig"),
            "alter_s": sight.get("alter_s"),
            "stale": sight.get("stale"),
            "hoeren": hearing if hearing else {},
            "anlass": anlass,
        }
        gwt.melde(c, "Okulus", "okulus", payload, sal)
