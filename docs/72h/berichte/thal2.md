# thal2 Bericht (Thalamus-Tor Neukalibrierung, 12.12.2026 ~03:00)
Volltext mit Tabelle: `docs/72h/AMYGDALA-THALAMUS.md` Abschnitt 10.
- Ursache 72 %: 268 von 375 verworfen = epq.mood 213 + immune.unit_down 44 (alle sev 0 "healthy") + omni.backend 11; nur wertgleiche Wiederholungen, die der Router ohnehin als `unchanged` verwirft. Rauschen, kein Fehlklassifizieren.
- Altkriterium 3a (0 verworfen bei immune.unit_down, Quote 5-60 %) bei diesem Strom nicht erfuellbar; Vorschlag 3a' (MUSS-Verlust 0, Alarm-Recall 1.0, GEAENDERT <= 1 %).
- Echte Luecke: gleich-schwere Zustandswechsel eines gewoehnten Kanals (connector on/off) wurden verworfen. Profil `guest/opt/mgd/profiles/thalamus-cal2.json` schliesst sie: dichtes Replay (Holdout) MUSS-Verlust 2 -> 0, Alarm-Recall 1.0, GEAENDERT-Verlust 0, Wiederholungen verworfen .940 -> .942, p99 7.3 us.
- Parity Python/Rust: 4 Laeufe, Differenz 0.0. Tests: thalamus_gate 22, amygdala 47, acc 17, okulus_thalamus 7, amythal 7 PASS.
Belege: `python3 amythal/thal2_replay.py --calm --dense [--profile guest/opt/mgd/profiles/thalamus-cal2.json]`, `python3 amythal/thal2_parity.py`, `amythal/results/thal2-replay.txt`.
Rueckweg: `guest/opt/mgd/mgd_thalamus_gate.py.vor-72h`, `test_mgd_thalamus_gate.py.vor-72h`; AKTIV-Flag nicht gesetzt; Gast-Image-Welle durch die Aufsicht noetig.
