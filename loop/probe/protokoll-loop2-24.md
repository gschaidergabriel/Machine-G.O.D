
## Zyklus 1 — 2026-12-12T02:37:54

- Hypothese: H01 (neu): Kanal sicht_neu: relay_z 3.0->2.5, h_max 0.9->0.95, tau_attack 120->60
- Bio-Prinzip: Habituation (Rankin 2009): staerkere Adaptation erlaubt niedrigere Relay-Schwelle; Organ: okulus_thalamus; Quelle: https://doi.org/10.1016/j.nlm.2008.09.012
- Overlay (Schatten): `{"cfg": {"h_max": 0.95, "relay_z": 2.5, "tau_attack": 60}}`; Schwelle: main >= +3 %
- Messung event_recall (Seeds [0, 1, 2, 3, 4]): vorher 0.833333, nachher 0.979167, relativ +17.5 %
  - Waechter ambient_relay_rate: 0.002827 -> 0.005655 (Regression +0.0028, Toleranz 0.01)
  - Waechter burst_recall: 1.0 -> 1.0 (Regression +0.0000, Toleranz 0.0)
- Holdout (Seeds +1000): relativ +6.4 % -> PASS
- Ergebnis: **PASS**; vorschlag (bestaetigt auf Holdout)
- Patch fuer die Aufsicht: H01-20261212-023754.json
- Gelesen: {"tabellen": 0, "verlauf": 0, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.02 s

## Zyklus 2 — 2026-12-12T02:37:54

- Hypothese: H05 (neu): Boost-Normalisierung je Wort, scale_target 0.6 (neuer Code in learn)
- Bio-Prinzip: Synaptische Skalierung (Turrigiano 2008): Summe der Gewichte je Wort ueber Kandidaten bleibt <= Ziel; Organ: gwt; Quelle: https://doi.org/10.1016/j.cell.2008.10.008
- Overlay (Schatten): `{"scale_target": 0.6}`; Schwelle: main >= +3 %
- Messung adapt_retain_acc (Seeds [0, 1, 2, 3, 4]): vorher 0.967222, nachher 0.972778, relativ +0.6 %
  - Waechter stable_acc: 1.0 -> 1.0 (Regression +0.0000, Toleranz 0.02)
- Ergebnis: **NULL**; NULL -> getestet, nichts uebernommen
- Gelesen: {"tabellen": 0, "verlauf": 1, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.27 s

## Zyklus 3 — 2026-12-12T02:37:54

- Hypothese: H10 (neu): gamma und Neuheitsgewicht per Replay auf Trainings-Episoden waehlen, auf anderen Seeds messen
- Bio-Prinzip: Replay-Konsolidierung im Schlaf: Offline-Fit auf aufgezeichneten Episoden (Overfitted Brain); Organ: eea; Quelle: https://arxiv.org/abs/2007.09560
- Overlay (Schatten): `{"mode": "replay_fit"}`; Schwelle: main >= +3 %
- Messung ignition_f1 (Seeds [0, 1, 2, 3, 4]): vorher 0.498333, nachher 1.0, relativ +100.7 %
  - Waechter recall: 0.533333 -> 1.0 (Regression -0.4667, Toleranz 0.05)
- Holdout (Seeds +1000): relativ +125.8 % -> PASS
- Ergebnis: **PASS**; vorschlag (bestaetigt auf Holdout)
- Patch fuer die Aufsicht: H10-20261212-023754.json
- Gelesen: {"tabellen": 0, "verlauf": 2, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.04 s

## Zyklus 4 — 2026-12-12T02:37:54

- Hypothese: H12 (neu): EPQ-Vektor wird mit Rate 0.3 zu einem langsam nachlaufenden Sollwert (tau 0.01) gezogen
- Bio-Prinzip: Allostase: Sollwert folgt chronischer Last (Zustandsregulierung); Organ: epq; Quelle: https://arxiv.org/abs/2109.06580
- Overlay (Schatten): `{"allo_rate": 0.3, "allo_tau": 0.01}`; Schwelle: main >= +3 %
- Messung sensitivity_in_chronic_load (Seeds [0, 1, 2, 3, 4]): vorher 0.0, nachher 0.368725, relativ +184.4 %
  - Waechter acute_response_pre: 0.290618 -> 0.202803 (Regression +0.0878, Toleranz 0.03)
  - Waechter recovery_abs_P_end: 0.954903 -> 0.624818 (Regression -0.3301, Toleranz 0.05)
- Ergebnis: **HARM** (guard: acute_response_pre); HARM -> getestet, nichts uebernommen
- Gelesen: {"tabellen": 0, "verlauf": 3, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.02 s

## Zyklus 5 — 2026-12-12T02:37:54

- Hypothese: H15 (neu): scale_target 1.0, Code in mgd_gwt.apply_reward (Overlay-Leseschicht)
- Bio-Prinzip: Synaptische Skalierung (Turrigiano 2008): Summe der Boosts je Wort bleibt <= Ziel; Organ: gwt; Quelle: https://doi.org/10.1016/j.cell.2008.10.008
- Overlay (Schatten): `{"scale_target": 1.0}`; Schwelle: main >= +3 %
- Messung adapt_retain_acc (Seeds [0, 1, 2, 3, 4]): vorher 0.967222, nachher 0.967222, relativ +0.0 %
  - Waechter stable_acc: 1.0 -> 1.0 (Regression +0.0000, Toleranz 0.02)
- Ergebnis: **NULL**; NULL -> getestet, nichts uebernommen
- Gelesen: {"tabellen": 0, "verlauf": 4, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.29 s

## Zyklus 6 — 2026-12-12T02:37:55

- Hypothese: H02 (neu): Kanal sicht_neu: tau_release 600->1800
- Bio-Prinzip: Habituation: langsame Erholung (spontaneous recovery) / stimulusspezifisch; Organ: okulus_thalamus; Quelle: https://doi.org/10.1016/j.nlm.2008.09.012
- Overlay (Schatten): `{"cfg": {"tau_release": 1800}}`; Schwelle: main >= +3 %
- Messung event_recall (Seeds [0, 1, 2, 3, 4]): vorher 0.833333, nachher 0.729167, relativ -12.5 %
  - Waechter ambient_relay_rate: 0.002827 -> 0.002827 (Regression +0.0000, Toleranz 0.01)
  - Waechter burst_recall: 1.0 -> 1.0 (Regression +0.0000, Toleranz 0.0)
- Ergebnis: **HARM** (main metric worse); HARM -> getestet, nichts uebernommen
- Gelesen: {"tabellen": 0, "verlauf": 5, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.01 s

## Zyklus 7 — 2026-12-12T02:37:55

- Hypothese: H06 (neu): alpha_up/alpha_down x (1+1.0*Ueberraschung), Ueberraschung = letzte Top-1 falsch
- Bio-Prinzip: Neuromodulation Locus coeruleus (Yu & Dayan 2005): Lernrate waechst nach unerwartetem Fehler; Organ: gwt; Quelle: https://doi.org/10.1016/j.neuron.2005.04.026
- Overlay (Schatten): `{"surprise_gain": 1.0}`; Schwelle: main >= +3 %
- Messung adapt_retain_acc (Seeds [0, 1, 2, 3, 4]): vorher 0.967222, nachher 0.977778, relativ +1.1 %
  - Waechter stable_acc: 1.0 -> 1.0 (Regression +0.0000, Toleranz 0.02)
- Ergebnis: **NULL**; NULL -> getestet, nichts uebernommen
- Gelesen: {"tabellen": 0, "verlauf": 6, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.27 s

## Zyklus 8 — 2026-12-12T02:37:55

- Hypothese: H11 (neu): q_step: Neuheitsgewicht 1.0->0.3
- Bio-Prinzip: Neuromodulation: nur lernbare Neuheit zaehlt (Gewicht 0.3); Organ: eea; Quelle: https://arxiv.org/abs/2411.06746
- Overlay (Schatten): `{"wts": [1, 1, 0.3]}`; Schwelle: main >= +3 %
- Messung ignition_f1 (Seeds [0, 1, 2, 3, 4]): vorher 0.498333, nachher 0.647619, relativ +30.0 %
  - Waechter recall: 0.533333 -> 0.733333 (Regression -0.2000, Toleranz 0.05)
- Holdout (Seeds +1000): relativ +5.7 % -> PASS
- Ergebnis: **PASS**; vorschlag (bestaetigt auf Holdout)
- Patch fuer die Aufsicht: H11-20261212-023755.json
- Gelesen: {"tabellen": 0, "verlauf": 7, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.01 s

## Zyklus 9 — 2026-12-12T02:37:55

- Hypothese: H13 (neu): allo_rate 0.15, allo_tau 0.005
- Bio-Prinzip: Allostase, milde Dosis; Organ: epq; Quelle: https://arxiv.org/abs/2406.08471
- Overlay (Schatten): `{"allo_rate": 0.15, "allo_tau": 0.005}`; Schwelle: main >= +3 %
- Messung sensitivity_in_chronic_load (Seeds [0, 1, 2, 3, 4]): vorher 0.0, nachher 0.08341, relativ +41.7 %
  - Waechter acute_response_pre: 0.290618 -> 0.248045 (Regression +0.0426, Toleranz 0.03)
  - Waechter recovery_abs_P_end: 0.954903 -> 0.61205 (Regression -0.3429, Toleranz 0.05)
- Ergebnis: **HARM** (guard: acute_response_pre); HARM -> getestet, nichts uebernommen
- Gelesen: {"tabellen": 0, "verlauf": 8, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.02 s

## Zyklus 10 — 2026-12-12T02:37:55

- Hypothese: H16 (neu): replay_n 6 Episoden, novel_gain aus mgd_eea_replay.fit (Konsolidierungs-Gate)
- Bio-Prinzip: Replay-Konsolidierung (CLS / Overfitted Brain): Offline-Fit auf aelteren Episoden, Annahme nur wenn die neueren zustimmen; Organ: eea; Quelle: https://arxiv.org/abs/2007.09560
- Overlay (Schatten): `{"replay_n": 6}`; Schwelle: main >= +3 %
- Messung ignition_f1 (Seeds [0, 1, 2, 3, 4]): vorher 0.498333, nachher 0.883636, relativ +77.3 %
  - Waechter recall: 0.533333 -> 0.8 (Regression -0.2667, Toleranz 0.05)
- Holdout (Seeds +1000): relativ +109.3 % -> PASS
- Ergebnis: **PASS**; vorschlag (bestaetigt auf Holdout)
- Patch fuer die Aufsicht: H16-20261212-023755.json
- Gelesen: {"tabellen": 0, "verlauf": 8, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.03 s

## Zyklus 11 — 2026-12-12T02:37:55

- Hypothese: H03 (neu): sicht_neu: Residuum zur per-Phase-Vorhersage (Periode per Autokorrelation), seas_a 0.5
- Bio-Prinzip: Predictive Coding (Rao & Ballard 1999): Kanal sieht nur den Vorhersagefehler zu einem periodischen Vorhersagewert; Organ: okulus_thalamus; Quelle: https://doi.org/10.1038/4580
- Overlay (Schatten): `{"mode": "seasonal"}`; Schwelle: main >= +3 %
- Messung event_recall (Seeds [0, 1, 2, 3, 4]): vorher 0.833333, nachher 0.791667, relativ -5.0 %
  - Waechter ambient_relay_rate: 0.002827 -> 0.002827 (Regression +0.0000, Toleranz 0.01)
  - Waechter burst_recall: 1.0 -> 1.0 (Regression +0.0000, Toleranz 0.0)
- Ergebnis: **HARM** (main metric worse); HARM -> getestet, nichts uebernommen
- Gelesen: {"tabellen": 0, "verlauf": 8, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.12 s

## Zyklus 12 — 2026-12-12T02:37:56

- Hypothese: H07 (neu): alle 20 Zuege Boosts x0.9, schwache Spuren (<0.02) loeschen; decay 0.98->1.0
- Bio-Prinzip: Schlaf-Downscaling (SHY, Tononi & Cirelli 2014); Organ: gwt; Quelle: https://doi.org/10.1016/j.neuron.2013.12.025
- Overlay (Schatten): `{"decay": 1.0, "shy_every": 20, "shy_factor": 0.9}`; Schwelle: main >= +3 %
- Messung adapt_retain_acc (Seeds [0, 1, 2, 3, 4]): vorher 0.967222, nachher 0.958333, relativ -0.9 %
  - Waechter stable_acc: 1.0 -> 1.0 (Regression +0.0000, Toleranz 0.02)
- Ergebnis: **NULL**; NULL -> getestet, nichts uebernommen
- Gelesen: {"tabellen": 0, "verlauf": 8, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.27 s

## Zyklus 13 — 2026-12-12T02:37:56

- Hypothese: H14 (neu): lr_next Untergrenze 0.02->0.05
- Bio-Prinzip: Metaplastizitaet: hoehere Lernraten-Untergrenze; Organ: epq; Quelle: https://arxiv.org/abs/2002.09571
- Overlay (Schatten): `{"lr_floor": 0.05}`; Schwelle: main >= +3 %
- Messung sensitivity_in_chronic_load (Seeds [0, 1, 2, 3, 4]): vorher 0.0, nachher 0.0, relativ +0.0 %
  - Waechter acute_response_pre: 0.290618 -> 0.290618 (Regression +0.0000, Toleranz 0.03)
  - Waechter recovery_abs_P_end: 0.954903 -> 0.954903 (Regression +0.0000, Toleranz 0.05)
- Ergebnis: **NULL**; NULL -> getestet, nichts uebernommen
- Gelesen: {"tabellen": 0, "verlauf": 8, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.02 s

## Zyklus 14 — 2026-12-12T02:37:56

- Hypothese: H17 (neu): pc_rate 0.5 (mgd_eea_pc.Residual), Strom mit periodischem Ablenker
- Bio-Prinzip: Predictive Coding (Rao & Ballard 1999): Neuheit = Residuum zur Periodenvorhersage; Organ: eea; Quelle: https://doi.org/10.1038/4580
- Overlay (Schatten): `{"pc_rate": 0.5}`; Schwelle: main >= +3 %
- Messung ignition_f1 (Seeds [0, 1, 2, 3, 4]): vorher 0.084444, nachher 0.413791, relativ +329.3 %
  - Waechter recall: 0.066667 -> 0.466667 (Regression -0.4000, Toleranz 0.05)
- Holdout (Seeds +1000): relativ +322.5 % -> PASS
- Ergebnis: **PASS**; vorschlag (bestaetigt auf Holdout)
- Patch fuer die Aufsicht: H17-20261212-023756.json
- Gelesen: {"tabellen": 0, "verlauf": 8, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.26 s

## Zyklus 15 — 2026-12-12T02:37:56

- Hypothese: H04 (neu): sicht_neu: mad_floor 0.04->0.02
- Bio-Prinzip: Predictive Coding + Praezisionsgewicht (Feldman & Friston 2010): kleinere mad_floor = hoehere Praezision; Organ: okulus_thalamus; Quelle: https://doi.org/10.3389/fnhum.2010.00215
- Overlay (Schatten): `{"cfg": {"mad_floor": 0.02}}`; Schwelle: main >= +3 %
- Messung event_recall (Seeds [0, 1, 2, 3, 4]): vorher 0.833333, nachher 0.833333, relativ +0.0 %
  - Waechter ambient_relay_rate: 0.002827 -> 0.004241 (Regression +0.0014, Toleranz 0.01)
  - Waechter burst_recall: 1.0 -> 1.0 (Regression +0.0000, Toleranz 0.0)
- Ergebnis: **NULL**; NULL -> getestet, nichts uebernommen
- Gelesen: {"tabellen": 0, "verlauf": 8, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.01 s

## Zyklus 16 — 2026-12-12T02:37:56

- Hypothese: H08 (neu): 2 Replays pro Zug der schwaechsten Themen
- Bio-Prinzip: Complementary Learning Systems / Replay (Konsolidierung); Organ: gwt; Quelle: https://arxiv.org/abs/2201.12604
- Overlay (Schatten): `{"replay_k": 2}`; Schwelle: main >= +3 %
- Messung adapt_retain_acc (Seeds [0, 1, 2, 3, 4]): vorher 0.967222, nachher 0.944444, relativ -2.4 %
  - Waechter stable_acc: 1.0 -> 1.0 (Regression +0.0000, Toleranz 0.02)
- Ergebnis: **NULL**; NULL -> getestet, nichts uebernommen
- Gelesen: {"tabellen": 0, "verlauf": 8, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.44 s

## Zyklus 17 — 2026-12-12T02:37:57

- Hypothese: H18 (neu): allo_rate 0.2, allo_tau 0.01, allo_max 0.5 (mgd_epq_allo.step)
- Bio-Prinzip: Allostase (Sterling): beschraenkter Sollwert folgt der chronischen Last; Organ: epq; Quelle: https://arxiv.org/abs/2109.06580
- Overlay (Schatten): `{"allo_max": 0.5, "allo_rate": 0.2, "allo_tau": 0.01}`; Schwelle: main >= +3 %
- Messung sensitivity_in_chronic_load (Seeds [0, 1, 2, 3, 4]): vorher 0.0, nachher 0.352327, relativ +176.2 %
  - Waechter acute_response_pre: 0.290618 -> 0.232964 (Regression +0.0577, Toleranz 0.03)
  - Waechter recovery_abs_P_end: 0.954903 -> 0.496012 (Regression -0.4589, Toleranz 0.05)
- Ergebnis: **HARM** (guard: acute_response_pre); HARM -> getestet, nichts uebernommen
- Gelesen: {"tabellen": 0, "verlauf": 8, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.02 s

## Zyklus 18 — 2026-12-12T02:37:57

- Hypothese: H09 (neu): alpha_down 0.15->0.30
- Bio-Prinzip: Asymmetrische LTD (schnelle Extinktion); Organ: gwt; Quelle: https://arxiv.org/abs/2012.10390
- Overlay (Schatten): `{"alpha_down": 0.3}`; Schwelle: main >= +3 %
- Messung adapt_retain_acc (Seeds [0, 1, 2, 3, 4]): vorher 0.967222, nachher 0.972778, relativ +0.6 %
  - Waechter stable_acc: 1.0 -> 1.0 (Regression +0.0000, Toleranz 0.02)
- Ergebnis: **NULL**; NULL -> getestet, nichts uebernommen
- Gelesen: {"tabellen": 0, "verlauf": 8, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.27 s

## Zyklus 19 — 2026-12-12T02:37:57

- Hypothese: H19 (neu): hab_a 0.35, hab_tau 1800 s auf dem Tick (mgd_bio_habit.Habituation) vor T.step
- Bio-Prinzip: Habituation mit Erholung (Rankin 2009): Gain des wiederkehrenden Uhr-Ticks sinkt, erholt sich langsam; Organ: okulus_thalamus; Quelle: https://doi.org/10.1016/j.nlm.2008.09.012
- Overlay (Schatten): `{"hab_a": 0.35, "hab_tau": 1800.0}`; Schwelle: main >= +3 %
- Messung event_recall (Seeds [0, 1, 2, 3, 4]): vorher 0.833333, nachher 0.916667, relativ +10.0 %
  - Waechter ambient_relay_rate: 0.002827 -> 0.001414 (Regression -0.0014, Toleranz 0.01)
  - Waechter burst_recall: 1.0 -> 1.0 (Regression +0.0000, Toleranz 0.0)
- Holdout (Seeds +1000): relativ +4.3 % -> PASS
- Ergebnis: **PASS**; vorschlag (bestaetigt auf Holdout)
- Patch fuer die Aufsicht: H19-20261212-023757.json
- Gelesen: {"tabellen": 0, "verlauf": 8, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.02 s

## Zyklus 20 — 2026-12-12T02:37:58

- Hypothese: H01 (wiederholung): Kanal sicht_neu: relay_z 3.0->2.5, h_max 0.9->0.95, tau_attack 120->60
- Bio-Prinzip: Habituation (Rankin 2009): staerkere Adaptation erlaubt niedrigere Relay-Schwelle; Organ: okulus_thalamus; Quelle: https://doi.org/10.1016/j.nlm.2008.09.012
- Overlay (Schatten): `{"cfg": {"h_max": 0.95, "relay_z": 2.5, "tau_attack": 60}}`; Schwelle: main >= +3 %
- Messung event_recall (Seeds [100, 101, 102, 103, 104]): vorher 0.916667, nachher 0.958333, relativ +4.5 %
  - Waechter ambient_relay_rate: 0.003393 -> 0.005089 (Regression +0.0017, Toleranz 0.01)
  - Waechter burst_recall: 1.0 -> 1.0 (Regression +0.0000, Toleranz 0.0)
- Holdout (Seeds +1000): relativ +14.6 % -> PASS
- Ergebnis: **PASS**; Wiederholung: vorschlag (bestaetigt auf Holdout)
- Patch fuer die Aufsicht: H01-20261212-023758.json
- Gelesen: {"tabellen": 0, "verlauf": 8, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.02 s

## Zyklus 21 — 2026-12-12T02:37:58

- Hypothese: H05 (wiederholung): Boost-Normalisierung je Wort, scale_target 0.6 (neuer Code in learn)
- Bio-Prinzip: Synaptische Skalierung (Turrigiano 2008): Summe der Gewichte je Wort ueber Kandidaten bleibt <= Ziel; Organ: gwt; Quelle: https://doi.org/10.1016/j.cell.2008.10.008
- Overlay (Schatten): `{"scale_target": 0.6}`; Schwelle: main >= +3 %
- Messung adapt_retain_acc (Seeds [100, 101, 102, 103, 104]): vorher 0.967778, nachher 0.972222, relativ +0.5 %
  - Waechter stable_acc: 1.0 -> 1.0 (Regression +0.0000, Toleranz 0.02)
- Ergebnis: **NULL**; Wiederholung: NULL -> getestet, nichts uebernommen
- Gelesen: {"tabellen": 0, "verlauf": 8, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.28 s

## Zyklus 22 — 2026-12-12T02:37:58

- Hypothese: H10 (wiederholung): gamma und Neuheitsgewicht per Replay auf Trainings-Episoden waehlen, auf anderen Seeds messen
- Bio-Prinzip: Replay-Konsolidierung im Schlaf: Offline-Fit auf aufgezeichneten Episoden (Overfitted Brain); Organ: eea; Quelle: https://arxiv.org/abs/2007.09560
- Overlay (Schatten): `{"mode": "replay_fit"}`; Schwelle: main >= +3 %
- Messung ignition_f1 (Seeds [100, 101, 102, 103, 104]): vorher 0.59536, nachher 1.0, relativ +68.0 %
  - Waechter recall: 0.633333 -> 1.0 (Regression -0.3667, Toleranz 0.05)
- Holdout (Seeds +1000): relativ +113.6 % -> PASS
- Ergebnis: **PASS**; Wiederholung: vorschlag (bestaetigt auf Holdout)
- Patch fuer die Aufsicht: H10-20261212-023758.json
- Gelesen: {"tabellen": 0, "verlauf": 8, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.04 s

## Zyklus 23 — 2026-12-12T02:37:58

- Hypothese: H12 (wiederholung): EPQ-Vektor wird mit Rate 0.3 zu einem langsam nachlaufenden Sollwert (tau 0.01) gezogen
- Bio-Prinzip: Allostase: Sollwert folgt chronischer Last (Zustandsregulierung); Organ: epq; Quelle: https://arxiv.org/abs/2109.06580
- Overlay (Schatten): `{"allo_rate": 0.3, "allo_tau": 0.01}`; Schwelle: main >= +3 %
- Messung sensitivity_in_chronic_load (Seeds [100, 101, 102, 103, 104]): vorher 0.0, nachher 0.329661, relativ +164.8 %
  - Waechter acute_response_pre: 0.334292 -> 0.235151 (Regression +0.0991, Toleranz 0.03)
  - Waechter recovery_abs_P_end: 0.943786 -> 0.637387 (Regression -0.3064, Toleranz 0.05)
- Ergebnis: **HARM** (guard: acute_response_pre); Wiederholung: HARM -> getestet, nichts uebernommen
- Gelesen: {"tabellen": 0, "verlauf": 8, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.02 s

## Zyklus 24 — 2026-12-12T02:37:58

- Hypothese: H15 (wiederholung): scale_target 1.0, Code in mgd_gwt.apply_reward (Overlay-Leseschicht)
- Bio-Prinzip: Synaptische Skalierung (Turrigiano 2008): Summe der Boosts je Wort bleibt <= Ziel; Organ: gwt; Quelle: https://doi.org/10.1016/j.cell.2008.10.008
- Overlay (Schatten): `{"scale_target": 1.0}`; Schwelle: main >= +3 %
- Messung adapt_retain_acc (Seeds [100, 101, 102, 103, 104]): vorher 0.967778, nachher 0.967778, relativ +0.0 %
  - Waechter stable_acc: 1.0 -> 1.0 (Regression +0.0000, Toleranz 0.02)
- Ergebnis: **NULL**; Wiederholung: NULL -> getestet, nichts uebernommen
- Gelesen: {"tabellen": 0, "verlauf": 8, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.26 s
