# loop4: 6 bio-inspirierte Kandidaten (H36-H41) testbar, 24 Zyklen Probelauf

Ziel: die 6 Kandidaten aus FORSCHUNG.md (c) als Bench-Adapter + Overlay-Schluessel + Register-Eintraege; Probelauf auf Host-Kopien. Details/Tabelle: docs/72h/LOOP.md Abschnitt LOOP4; Rohprotokoll loop/probe/protokoll-loop4-24.md.

Ergebnis (synthetische Stroeme, nur Vorschlaege): 3 PASS (H36 +7.3 %/Holdout +10.7 %, H38 +39.8 %/+39.1 %, H41 +13.0 %/+18.6 %), 2 NULL (H39 +0.9 %, H40 -0.7 %), 1 HARM (H37: Vergessen -41 %, aber Neulernen-Waechter 0.041 -> 0.168).

Belege:
- `python3 guest/opt/mgd/test_mgd_loop.py` und `python3 guest/opt/mgd/test_mgd_overlay_live.py`: 0 FAIL; pytest 25 passed (beide Dateien); pytest gwt/eea/bio_habit 71 passed.
- Basiswerte bit-identisch: Test `test_loop4_old_adapters_bit_identical` (SHA 7fb6080b02a2 ueber 52 Laeufe der 13 alten Adapter, vor den Aenderungen aufgezeichnet).
- Probelauf: `MGD_LOOP_HOME=loop/probe/state-loop4 MGD_UNIFIED_DB=loop/probe/loop4.db MGD_LOOP_REGISTER=loop/hypothesen.json python3 guest/opt/mgd/mgd_loop.py run --no-propose` x 24: Exit 0 je Zyklus, 24x "Live-Dateien unveraendert: True", Hash der 6 Organdateien vorher == nachher.
- Quellen-Pruefung (Crossref/arXiv-API + HTTP-Code) siehe LOOP.md; 3 Verlage (APA, Science, J. Neurosci.) liefern 403 an doi.org, Titel ueber Crossref belegt.

Geaenderte Dateien (Backups *.vor-loop4): loop/mgd_loop_bench.py, loop/hypothesen.json (32 -> 38), guest/opt/mgd/mgd_loop.py (nur SPEC), guest/opt/mgd/mgd_overlay_live.py (BOUNDS, ORGAN_ADAPTERS), guest/opt/mgd/test_mgd_overlay_live.py (+3 Tests), docs/72h/LOOP.md, loop4-patches/MANIFEST.add. Rueckweg: .vor-loop4 zurueckkopieren.
Offen/Grenzen: kein Organ liest die neuen Schluessel (Organ-Patch waere ein eigener Schritt); EEA hat keinen Fehlerpuffer/Langsamspeicher, GWT kein `context_uncertainty`; Strome synthetisch, H38-Basis wurde vor dem Lauf von einem Strohmann auf eine Oja-Regel umgestellt; Schwelle +3 % laut Auftrag (Forschungsschwellen 5/10 % bei H36/H37 ebenfalls erreicht).
