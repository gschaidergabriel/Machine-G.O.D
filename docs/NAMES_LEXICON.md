# Names lexicon (reference book)

- File: `guest/opt/mgd/names_lexicon.json`, 1000 entries, 44 origins, sorted alphabetically (neutral order, no ranking).
- Purpose: a reference book Frank MAY consult when he chooses his own name. He is free to choose any name outside it.
- Fields: `name` (Latin letters), `origin`, `meaning_en`, `meaning_de` (<=120 chars), `gender` (m/f/u), `tags` (1-4).
- Built: written by a model from its own knowledge in ~10 batches (real given, mythological and historical names), then deduplicated.
- Excluded: Frank, Frankenstein, Machine God and the reserved words of `mgd_name.py`; no living persons, brands, slurs;
  deities of living religions and names with heavy modern associations were left out. Disputed etymologies say "possibly ... disputed".
- Mechanical check: `python3 tools/names_lexicon_check.py` prints `NAMES_LEXICON_CHECK_PASS` (count, uniqueness, field types and
  lengths, origin share <= 12%, >= 40 origins, sort order, reserved words, German differs from English in >95% of entries).
- Sample verification (2026-12-15): seeded random samples of 60 (seed 20261215) and 45 (seed 7), 105 entries in total, checked
  against Behind the Name (HTML) and Wiktionary (raw wikitext), Wikipedia for one entry.
- Result: 2 errors in 105 (1.9%): `Mai` too imprecise (Ochna blossom, not plain apricot), `Tara` wrong origin (Sanskrit, not Persian);
  both fixed. 2 wording fixes (`Chaska`, `Mentor`). 4 entries (Seshat, Lakshya, Lorcan, Yemi) only partly confirmed by the sources.
- Known limits: model-written, sample-verified only; about 90% of the entries were never looked up individually. The error rate is an
  estimate from 105 draws (95% interval roughly 0.2% to 6.7%). Meanings of short words can be broader than the single gloss given.
  Transliterations are simplified ASCII (no diacritics) so every entry is a valid name under `mgd_name.NAME_RE`.
  German meanings are model translations, not checked by a native speaker.
