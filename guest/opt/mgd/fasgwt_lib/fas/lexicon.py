"""Optional, separately pinned whole-program words derived from replayed evidence."""
from collections import defaultdict
from .language import BOOK_HASH, OPS, WORDS, FASError, canonical, decode, digest, packet, resolve
from .runtime import replay

RESERVED = tuple(word for word in WORDS if word not in OPS)
SCHEMA = "fas.lexicon/1"
FRAME = "fas.phrase/1"


def validate(manifest, expected_hash):
    if (type(manifest) is not dict or manifest.keys() != {"schema", "book_sha256", "entries"}
            or manifest["schema"] != SCHEMA or manifest["book_sha256"] != BOOK_HASH):
        raise FASError("Falsches Lexikonformat oder Basiscodebuch.")
    entries = manifest["entries"]
    if type(entries) is not dict or len(entries) > len(RESERVED):
        raise FASError("Zu viele oder ungültige Lexikoneinträge.")
    seen = set()
    for word, body in entries.items():
        if word not in RESERVED or type(body) is not str or len(body) <= 3:
            raise FASError("Ungültiges Kurzwort oder Überschneidung mit dem Sprachkern.")
        decode(body)
        if body in seen:
            raise FASError("Mehrdeutige Rückübersetzung im Lexikon.")
        seen.add(body)
    if digest(manifest) != expected_hash:
        raise FASError("Lexikon weicht vom lokal gewählten SHA-256 ab.")
    return entries


def learn(episodes, *, allow=(), min_support=2):
    """Each episode is (base packet, initial state, replay receipt). Learn only exact full programs."""
    if type(min_support) is not int or min_support < 2:
        raise FASError("Ein Kurzwort benötigt mindestens zwei verschiedene Ereignisse.")
    evidence = defaultdict(set)
    for message, state, receipt in episodes:
        replay(message, state, receipt, allow=allow)
        wire = message["wire"]
        if len(wire) > 3:
            evidence[wire].add(state["test"]["id"])
    candidates = []
    for body, sources in evidence.items():
        if len(sources) < min_support:
            continue
        # Entries each pay two strings, punctuation, and (except the first) a comma.
        marginal_bytes = len(canonical({RESERVED[0]: body})) - 1
        gain = (len(body) - 3) * len(sources) - marginal_bytes
        if gain > 0:
            candidates.append((gain, body, len(sources)))
    candidates.sort(key=lambda row: (-row[0], row[1]))
    entries, support = {}, {}
    for word, (_, body, count) in zip(RESERVED, candidates):
        entries[word], support[word] = body, count
    manifest = {"schema": SCHEMA, "book_sha256": BOOK_HASH, "entries": entries}
    return {"manifest": manifest, "sha256": digest(manifest), "distinct_events_per_word": support,
            "manifest_bytes": len(canonical(manifest))}


def shorten(wire, manifest, *, expected_hash):
    """Use a short word when available. A novel composition travels as a regular pinned packet."""
    entries = validate(manifest, expected_hash)
    base = packet(wire)
    for word, program in entries.items():
        if program == wire:
            return {"schema": FRAME, "lexicon_sha256": expected_hash, "word": word, "ast_sha256": base["ast_sha256"]}
    return base


def expand(message, manifest, *, expected_hash):
    """Validate both the local pin and the incoming frame before exposing a base packet."""
    entries = validate(manifest, expected_hash)
    if type(message) is not dict:
        raise FASError("Ungültige Nachricht.")
    if "schema" not in message:
        resolve(message)
        return dict(message)
    if (message.keys() != {"schema", "lexicon_sha256", "word", "ast_sha256"}
            or message["schema"] != FRAME or message["lexicon_sha256"] != expected_hash
            or type(message["word"]) is not str or message["word"] not in entries):
        raise FASError("Unbekanntes Kurzwort, fremde Version oder falsche Nachrichtenfelder.")
    base = packet(entries[message["word"]])
    if message["ast_sha256"] != base["ast_sha256"]:
        raise FASError("Kurzwort und erwartete Bedeutung widersprechen einander.")
    return base
