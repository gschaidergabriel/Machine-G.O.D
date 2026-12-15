
## Zyklus 1 — 2026-12-11T17:00:31

- Hypothese: H01 (neu): Kanal sicht_neu: relay_z 3.0->2.5, h_max 0.9->0.95, tau_attack 120->60
- Bio-Prinzip: Habituation (Rankin 2009): staerkere Adaptation erlaubt niedrigere Relay-Schwelle; Organ: okulus_thalamus; Quelle: https://doi.org/10.1016/j.nlm.2008.09.012
- Overlay (Schatten): `{"cfg": {"h_max": 0.95, "relay_z": 2.5, "tau_attack": 60}}`; Schwelle: main >= +3 %
- Messung event_recall (Seeds [0, 1, 2, 3, 4]): vorher 0.833333, nachher 0.979167, relativ +17.5 %
  - Waechter ambient_relay_rate: 0.002827 -> 0.005655 (Regression +0.0028, Toleranz 0.01)
  - Waechter burst_recall: 1.0 -> 1.0 (Regression +0.0000, Toleranz 0.0)
- Holdout (Seeds +1000): relativ +6.4 % -> PASS
- Ergebnis: **PASS**; vorschlag (bestaetigt auf Holdout)
- Patch fuer die Aufsicht: H01-20261211-170031.json
- Gelesen: {"tabellen": 0, "verlauf": 0, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.03 s

## Zyklus 2 — 2026-12-11T17:00:31

- Hypothese: H05 (neu): Boost-Normalisierung je Wort, scale_target 0.6 (neuer Code in learn)
- Bio-Prinzip: Synaptische Skalierung (Turrigiano 2008): Summe der Gewichte je Wort ueber Kandidaten bleibt <= Ziel; Organ: gwt; Quelle: https://doi.org/10.1016/j.cell.2008.10.008
- Overlay (Schatten): `{"scale_target": 0.6}`; Schwelle: main >= +3 %
- Messung adapt_retain_acc (Seeds [0, 1, 2, 3, 4]): vorher 0.967222, nachher 0.972778, relativ +0.6 %
  - Waechter stable_acc: 1.0 -> 1.0 (Regression +0.0000, Toleranz 0.02)
- Ergebnis: **NULL**; NULL -> getestet, nichts uebernommen
- Gelesen: {"tabellen": 0, "verlauf": 1, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.27 s

## Zyklus 3 — 2026-12-11T17:00:31

- Hypothese: H10 (neu): gamma und Neuheitsgewicht per Replay auf Trainings-Episoden waehlen, auf anderen Seeds messen
- Bio-Prinzip: Replay-Konsolidierung im Schlaf: Offline-Fit auf aufgezeichneten Episoden (Overfitted Brain); Organ: eea; Quelle: https://arxiv.org/abs/2007.09560
- Overlay (Schatten): `{"mode": "replay_fit"}`; Schwelle: main >= +3 %
- Messung ignition_f1 (Seeds [0, 1, 2, 3, 4]): vorher 0.498333, nachher 1.0, relativ +100.7 %
  - Waechter recall: 0.533333 -> 1.0 (Regression -0.4667, Toleranz 0.05)
- Holdout (Seeds +1000): relativ +125.8 % -> PASS
- Ergebnis: **PASS**; vorschlag (bestaetigt auf Holdout)
- Patch fuer die Aufsicht: H10-20261211-170031.json
- Gelesen: {"tabellen": 0, "verlauf": 2, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.05 s
