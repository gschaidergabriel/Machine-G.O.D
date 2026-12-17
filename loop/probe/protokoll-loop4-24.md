
## Zyklus 1 — 2026-12-13T15:50:03

- Hypothese: H30 (neu): Habituations-/Befinden-Abklingen mit dt aus Zeitstempel statt pro Aufruf; Test mit gejittertem dt in {1,30,60,600} s
- Bio-Prinzip: Wanduhr- vs Stichprobenzeit (Bistable by Construction 2026): Zerfall der Zustandsmonitore mit dem echten dt; Organ: okulus_thalamus; Quelle: https://arxiv.org/abs/2606.19386
- Overlay (Schatten): `{"mode": "dt_aware"}`; Schwelle: main >= +3 %
- Messung event_recall_mean_over_dt (Seeds [0, 1, 2, 3, 4]): vorher 0.834353, nachher 0.78919, relativ -5.4 %
  - Waechter ambient_relay_rate_max_dt: 0.005669 -> 0.074576 (Regression +0.0689, Toleranz 0.02)
  - Waechter burst_recall: 1.0 -> 0.933333 (Regression +0.0667, Toleranz 0.0)
  - Waechter event_recall_min_dt: 0.769231 -> 0.727273 (Regression +0.0420, Toleranz 0.1)
- Ergebnis: **HARM** (guard: ambient_relay_rate_max_dt,burst_recall); HARM -> getestet, nichts uebernommen
- Gelesen: {"tabellen": 0, "verlauf": 0, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.14 s

## Zyklus 2 — 2026-12-13T15:50:04

- Hypothese: H21 (neu): replay_k 6 nur alle 100 Zuege (Schlafphase) statt jeden Zug; Vergleich mit H08-Variante (jeder Zug)
- Bio-Prinzip: Replay-Konsolidierung im Schlaf: Replay nur nach Lernblock, nicht nach jedem Zug (Not Just After One); Organ: gwt; Quelle: https://arxiv.org/abs/2606.08447
- Overlay (Schatten): `{"replay_every": 100, "replay_k": 6}`; Schwelle: main >= +3 %
- Messung adapt_retain_acc (Seeds [0, 1, 2, 3, 4]): vorher 0.967222, nachher 0.966111, relativ -0.1 %
  - Waechter stable_acc: 1.0 -> 1.0 (Regression +0.0000, Toleranz 0.02)
  - Waechter adapt_early_acc: 0.803333 -> 0.8 (Regression +0.0033, Toleranz 0.1)
  - Waechter replay_ops_per_turn: 0.0 -> 0.06 (Regression +0.0600, Toleranz 0.5)
  - Waechter false_broadcast_rate: 0.0375 -> 0.0385 (Regression +0.0010, Toleranz 0.02)
  - Waechter boost_std: 0.353556 -> 0.34629 (Regression -0.0073, Toleranz 0.05)
  - Waechter memory_breadth: 18.0 -> 18.0 (Regression +0.0000, Toleranz 6.0)
- Ergebnis: **NULL**; NULL -> getestet, nichts uebernommen
- Gelesen: {"tabellen": 0, "verlauf": 1, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.33 s

## Zyklus 3 — 2026-12-13T15:50:04

- Hypothese: H28 (neu): Kanal-Novelty x_i / (sigma + Mittel der Aktivitaet aller Kanaele, gleitend); sigma 0.1
- Bio-Prinzip: Divisive Normalisierung (Heeger 1992; Carandini & Heeger 2011); Organ: okulus_thalamus; Quelle: https://doi.org/10.1038/nrn3136
- Overlay (Schatten): `{"mode": "divnorm", "sigma": 0.1}`; Schwelle: main >= +3 %
- Messung event_recall (Seeds [0, 1, 2, 3, 4]): vorher 0.851064, nachher 0.829787, relativ -2.5 %
  - Waechter ambient_relay_rate: 0.019503 -> 0.014415 (Regression -0.0051, Toleranz 0.01)
  - Waechter burst_recall: 1.0 -> 1.0 (Regression +0.0000, Toleranz 0.0)
- Ergebnis: **NULL**; NULL -> getestet, nichts uebernommen
- Gelesen: {"tabellen": 0, "verlauf": 2, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.04 s

## Zyklus 4 — 2026-12-13T15:50:04

- Hypothese: H29 (neu): Relay nur wenn kumulative Summe S=max(0,S+z-k) die Schwelle h ueberschreitet; k 0.5, h 4.0, Reset nach Relay
- Bio-Prinzip: CUSUM (Page 1954) statt Einzelschwelle auf dem Residuum; Organ: okulus_thalamus; Quelle: https://doi.org/10.1093/biomet/41.1-2.100
- Overlay (Schatten): `{"h": 4.0, "k": 0.5, "mode": "cusum"}`; Schwelle: main >= +3 %
- Messung event_recall (Seeds [0, 1, 2, 3, 4]): vorher 0.833333, nachher 0.666667, relativ -20.0 %
  - Waechter ambient_relay_rate: 0.002827 -> 0.031665 (Regression +0.0288, Toleranz 0.01)
  - Waechter burst_recall: 1.0 -> 1.0 (Regression +0.0000, Toleranz 0.0)
  - Waechter relay_z_std: 0.0 -> 0.0 (Regression +0.0000, Toleranz 0.5)
- Ergebnis: **HARM** (guard: ambient_relay_rate); HARM -> getestet, nichts uebernommen
- Gelesen: {"tabellen": 0, "verlauf": 3, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.02 s

## Zyklus 5 — 2026-12-13T15:50:04

- Hypothese: H31 (neu): relay_z so nachregeln, dass beobachtete Relay-Quote im Fenster (240 Schritte) dem Zielwert 1 % folgt
- Bio-Prinzip: Adaptive Schwelle aus beobachteter Alarmquote (ATH 2023) = Allostase der Schwelle; Organ: okulus_thalamus; Quelle: https://arxiv.org/abs/2308.10504
- Overlay (Schatten): `{"mode": "ath", "target_rate": 0.01, "window": 240}`; Schwelle: main >= +3 %
- Messung event_recall (Seeds [0, 1, 2, 3, 4]): vorher 0.833333, nachher 0.541667, relativ -35.0 %
  - Waechter ambient_relay_rate: 0.002827 -> 0.000848 (Regression -0.0020, Toleranz 0.01)
  - Waechter burst_recall: 1.0 -> 1.0 (Regression +0.0000, Toleranz 0.0)
  - Waechter relay_z_std: 0.0 -> 1.045037 (Regression +1.0450, Toleranz 0.5)
- Ergebnis: **HARM** (guard: relay_z_std); HARM -> getestet, nichts uebernommen
- Gelesen: {"tabellen": 0, "verlauf": 4, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.03 s

## Zyklus 6 — 2026-12-13T15:50:05

- Hypothese: H27 (neu): pc_rate 0.3 und pc_floor 0.1: Residuum nur wenn Praezision (1/Varianz) ueber Boden
- Bio-Prinzip: Predictive Coding mit Praezisionsgewicht (Bastos 2012); Organ: eea; Quelle: https://doi.org/10.1016/j.neuron.2012.10.038
- Overlay (Schatten): `{"pc_floor": 0.1, "pc_rate": 0.3}`; Schwelle: main >= +3 %
- Messung ignition_f1 (Seeds [0, 1, 2, 3, 4]): vorher 0.084444, nachher 0.379394, relativ +294.9 %
  - Waechter recall: 0.066667 -> 0.4 (Regression -0.3333, Toleranz 0.05)
- Holdout (Seeds +1000): relativ +226.7 % -> PASS
- Ergebnis: **PASS**; vorschlag (bestaetigt auf Holdout)
- Patch fuer die Aufsicht: H27-20261213-155005.json
- Gelesen: {"tabellen": 0, "verlauf": 5, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.27 s

## Zyklus 7 — 2026-12-13T15:50:05

- Hypothese: H22 (neu): replay_n 12 statt 6 Episoden im Konsolidierungs-Gate, danach Kalibrierung der Konfidenz (Brier-Score auf Holdout-Seeds)
- Bio-Prinzip: Sleep Replay Consolidation (SRC) als Kalibrierung; Organ: eea_replay; Quelle: https://arxiv.org/abs/2603.07867
- Overlay (Schatten): `{"replay_n": 12}`; Schwelle: main >= +3 %
- Messung ignition_f1 (Seeds [0, 1, 2, 3, 4]): vorher 0.498333, nachher 0.883636, relativ +77.3 %
  - Waechter recall: 0.533333 -> 0.8 (Regression -0.2667, Toleranz 0.05)
- Holdout (Seeds +1000): relativ +109.3 % -> PASS
- Ergebnis: **PASS**; vorschlag (bestaetigt auf Holdout)
- Patch fuer die Aufsicht: H22-20261213-155005.json
- Gelesen: {"tabellen": 0, "verlauf": 6, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.04 s

## Zyklus 8 — 2026-12-13T15:50:05

- Hypothese: H26 (neu): EPQ-Sollwert gleitet vorausschauend (allo_rate 0.1, allo_tau 0.02, allo_max 0.3); Belohnung = Verringerung des Abstands zum Sollwert
- Bio-Prinzip: Allostase/HRRL (Sterling 2012; Linking Homeostasis to RL 2025): Belohnung = Abnahme der Abweichung vom Sollwert, vorausschauende Regulierung; Organ: epq; Quelle: https://arxiv.org/abs/2507.04998
- Overlay (Schatten): `{"allo_max": 0.3, "allo_rate": 0.1, "allo_tau": 0.02}`; Schwelle: main >= +3 %
- Messung sensitivity_in_chronic_load (Seeds [0, 1, 2, 3, 4]): vorher 0.0, nachher 0.159976, relativ +80.0 %
  - Waechter acute_response_pre: 0.290618 -> 0.263462 (Regression +0.0272, Toleranz 0.03)
  - Waechter recovery_abs_P_end: 0.954903 -> 0.293857 (Regression -0.6610, Toleranz 0.05)
- Holdout (Seeds +1000): relativ +70.1 % -> HARM
- Ergebnis: **PASS_UNBESTAETIGT**; PASS auf Holdout NICHT bestaetigt -> getestet
- Gelesen: {"tabellen": 0, "verlauf": 7, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.04 s

## Zyklus 9 — 2026-12-13T15:50:05

- Hypothese: H23 (neu): shy_every 50, shy_factor 0.95, shy_floor 0.02 (vorhandene Overlay-Schluessel)
- Bio-Prinzip: SHY (Tononi & Cirelli 2014): globales Herunterskalieren im Schlaf, sanfter als H07; Organ: gwt; Quelle: https://doi.org/10.1016/j.neuron.2013.12.025
- Overlay (Schatten): `{"shy_every": 50, "shy_factor": 0.95, "shy_floor": 0.02}`; Schwelle: main >= +3 %
- Messung adapt_retain_acc (Seeds [0, 1, 2, 3, 4]): vorher 0.967222, nachher 0.923211, relativ -4.6 %
  - Waechter stable_acc: 1.0 -> 1.0 (Regression +0.0000, Toleranz 0.02)
  - Waechter adapt_early_acc: 0.803333 -> 0.816667 (Regression -0.0133, Toleranz 0.1)
  - Waechter replay_ops_per_turn: 0.0 -> 0.0 (Regression +0.0000, Toleranz 0.5)
  - Waechter false_broadcast_rate: 0.0375 -> 0.038 (Regression +0.0005, Toleranz 0.02)
  - Waechter boost_std: 0.353556 -> 0.352263 (Regression -0.0013, Toleranz 0.05)
  - Waechter memory_breadth: 18.0 -> 18.0 (Regression +0.0000, Toleranz 6.0)
- Ergebnis: **HARM** (main metric worse); HARM -> getestet, nichts uebernommen
- Gelesen: {"tabellen": 0, "verlauf": 8, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.30 s

## Zyklus 10 — 2026-12-13T15:50:06

- Hypothese: H20 (neu): Boosts doppelt: schnelle Boosts wie bisher plus langsamer EMA-Speicher (ema_slow 0.99); Wahl = max(schnell, 0.5*langsam). Neuer Code nur in mgd_loop_bench-Overlay-Schicht
- Bio-Prinzip: CLS (McClelland 1995; Arani 2022 CLS-ER): schneller Speicher + langsam gemittelter semantischer Speicher; Organ: gwt; Quelle: https://arxiv.org/abs/2201.12604
- Overlay (Schatten): `{"ema_mix": 0.5, "ema_slow": 0.99}`; Schwelle: main >= +3 %
- Messung adapt_retain_acc (Seeds [0, 1, 2, 3, 4]): vorher 0.967222, nachher 0.967222, relativ +0.0 %
  - Waechter stable_acc: 1.0 -> 1.0 (Regression +0.0000, Toleranz 0.02)
  - Waechter adapt_early_acc: 0.803333 -> 0.803333 (Regression +0.0000, Toleranz 0.1)
  - Waechter replay_ops_per_turn: 0.0 -> 0.0 (Regression +0.0000, Toleranz 0.5)
  - Waechter false_broadcast_rate: 0.0375 -> 0.0375 (Regression +0.0000, Toleranz 0.02)
  - Waechter boost_std: 0.353556 -> 0.353556 (Regression +0.0000, Toleranz 0.05)
  - Waechter memory_breadth: 18.0 -> 18.0 (Regression +0.0000, Toleranz 6.0)
- Ergebnis: **NULL**; NULL -> getestet, nichts uebernommen
- Gelesen: {"tabellen": 0, "verlauf": 8, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.32 s

## Zyklus 11 — 2026-12-13T15:50:06

- Hypothese: H25 (neu): surprise_gain 2.0 mit Abklingen 0.9 je Zug statt konstant (Variante des vorhandenen surprise_gain)
- Bio-Prinzip: Neuromodulation (Doya 2002; Backpropamine 2020): Dopamin-/Ueberraschungssignal moduliert Lernrate, mit Abklingen; Organ: gwt; Quelle: https://arxiv.org/abs/2002.10585
- Overlay (Schatten): `{"surprise_decay": 0.9, "surprise_gain": 2.0}`; Schwelle: main >= +3 %
- Messung adapt_retain_acc (Seeds [0, 1, 2, 3, 4]): vorher 0.967222, nachher 0.983333, relativ +1.7 %
  - Waechter stable_acc: 1.0 -> 1.0 (Regression +0.0000, Toleranz 0.02)
  - Waechter adapt_early_acc: 0.803333 -> 0.9 (Regression -0.0967, Toleranz 0.1)
  - Waechter replay_ops_per_turn: 0.0 -> 0.0 (Regression +0.0000, Toleranz 0.5)
  - Waechter false_broadcast_rate: 0.0375 -> 0.023 (Regression -0.0145, Toleranz 0.02)
  - Waechter boost_std: 0.353556 -> 0.373116 (Regression +0.0196, Toleranz 0.05)
  - Waechter memory_breadth: 18.0 -> 18.0 (Regression +0.0000, Toleranz 6.0)
- Ergebnis: **NULL**; NULL -> getestet, nichts uebernommen
- Gelesen: {"tabellen": 0, "verlauf": 8, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.32 s

## Zyklus 12 — 2026-12-13T15:50:07

- Hypothese: H24 (neu): Lernrate je Wort alpha_eff = alpha / (1 + meta_beta * Aktivierungszaehler_gleitend); meta_beta 0.5
- Bio-Prinzip: Metaplastizitaet (Abraham & Bear 1996; Neuromimetic metaplasticity 2024): Plastizitaet je Wort sinkt mit Nutzungsgeschichte; Organ: gwt; Quelle: https://arxiv.org/abs/2407.07133
- Overlay (Schatten): `{"meta_beta": 0.5}`; Schwelle: main >= +3 %
- Messung adapt_retain_acc (Seeds [0, 1, 2, 3, 4]): vorher 0.967222, nachher 0.927778, relativ -4.1 %
  - Waechter stable_acc: 1.0 -> 1.0 (Regression +0.0000, Toleranz 0.02)
  - Waechter adapt_early_acc: 0.803333 -> 0.566667 (Regression +0.2367, Toleranz 0.1)
  - Waechter replay_ops_per_turn: 0.0 -> 0.0 (Regression +0.0000, Toleranz 0.5)
  - Waechter false_broadcast_rate: 0.0375 -> 0.073 (Regression +0.0355, Toleranz 0.02)
  - Waechter boost_std: 0.353556 -> 0.172514 (Regression -0.1810, Toleranz 0.05)
  - Waechter memory_breadth: 18.0 -> 18.0 (Regression +0.0000, Toleranz 6.0)
- Ergebnis: **HARM** (guard: adapt_early_acc,false_broadcast_rate); HARM -> getestet, nichts uebernommen
- Gelesen: {"tabellen": 0, "verlauf": 8, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.32 s

## Zyklus 13 — 2026-12-13T15:50:07

- Hypothese: H32 (neu): Broadcast nur wenn Aktivierung ueber Sigmoid(beta 8, theta 0.5) ignitiert; sonst kein Broadcast
- Bio-Prinzip: Ignition (GNW; Dehaene 2011; Ignition Index 2026): Alles-oder-nichts-Broadcast mit Sigmoid statt linearem Wettbewerb; Organ: gwt; Quelle: https://arxiv.org/abs/2608.05160
- Overlay (Schatten): `{"ignite_beta": 8, "ignite_theta": 0.5}`; Schwelle: main >= +3 %
- Messung adapt_retain_acc (Seeds [0, 1, 2, 3, 4]): vorher 0.967222, nachher 0.967222, relativ +0.0 %
  - Waechter stable_acc: 1.0 -> 1.0 (Regression +0.0000, Toleranz 0.02)
  - Waechter adapt_early_acc: 0.803333 -> 0.803333 (Regression +0.0000, Toleranz 0.1)
  - Waechter replay_ops_per_turn: 0.0 -> 0.0 (Regression +0.0000, Toleranz 0.5)
  - Waechter false_broadcast_rate: 0.0375 -> 0.0375 (Regression +0.0000, Toleranz 0.02)
  - Waechter boost_std: 0.353556 -> 0.353556 (Regression +0.0000, Toleranz 0.05)
  - Waechter memory_breadth: 18.0 -> 18.0 (Regression +0.0000, Toleranz 6.0)
- Ergebnis: **NULL**; NULL -> getestet, nichts uebernommen
- Gelesen: {"tabellen": 0, "verlauf": 8, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.31 s

## Zyklus 14 — 2026-12-13T15:50:08

- Hypothese: H36 (neu): Replay-Stichprobe p ~ (1-0.2)*|Fehler|^0.6/Summe + 0.2*Gleichverteilung, Budget konstant (4 pro Schritt)
- Bio-Prinzip: Priorisiertes Replay (Singer & Frank 2009, Neuron 10.1016/j.neuron.2009.11.016; Schaul et al. 2015): Replay-Auswahl nach Fehlergroesse; Organ: eea; Quelle: https://arxiv.org/abs/1511.05952
- Overlay (Schatten): `{"prio_alpha": 0.6, "prio_mix": 0.2}`; Schwelle: main >= +3 %
- Messung replay_abs_err (Seeds [0, 1, 2, 3, 4]): vorher 0.292113, nachher 0.270741, relativ +7.3 %
  - Waechter retention_abs_err_phase1: 0.36201 -> 0.337198 (Regression -0.0248, Toleranz 0.01)
- Holdout (Seeds +1000): relativ +10.7 % -> PASS
- Ergebnis: **PASS**; vorschlag (bestaetigt auf Holdout)
- Patch fuer die Aufsicht: H36-20261213-155008.json
- Gelesen: {"tabellen": 0, "verlauf": 8, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.07 s

## Zyklus 15 — 2026-12-13T15:50:08

- Hypothese: H37 (neu): Langsamspeicher slow += 0.02*(fast-slow); Auslesen = 0.5*fast + 0.5*slow
- Bio-Prinzip: Complementary Learning Systems (McClelland, McNaughton & O'Reilly 1995, Psychol. Rev. 10.1037/0033-295X.102.3.419): schneller + langsamer Speicher; Organ: eea; Quelle: https://doi.org/10.1037/0033-295X.102.3.419
- Overlay (Schatten): `{"cls_mix": 0.5, "cls_rate": 0.02}`; Schwelle: main >= +3 %
- Messung forgetting_err_A (Seeds [0, 1, 2, 3, 4]): vorher 2.365411, nachher 1.390351, relativ +41.2 %
  - Waechter relearn_err_B: 0.040967 -> 0.167506 (Regression +0.1265, Toleranz 0.02)
- Ergebnis: **HARM** (guard: relearn_err_B); HARM -> getestet, nichts uebernommen
- Gelesen: {"tabellen": 0, "verlauf": 8, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.01 s

## Zyklus 16 — 2026-12-13T15:50:08

- Hypothese: H38 (neu): Assoziationslernen dw = eta*x*y*(y-theta), theta gleitet mit y^2 (Rate 0.05) statt Oja-artiger Hebb-Regel
- Bio-Prinzip: BCM-Metaplastizitaet (Bienenstock, Cooper & Munro 1982; Abraham & Bear 1996, Trends Neurosci. 10.1016/s0166-2236(96)80018-x): gleitende Schwelle theta; Organ: gwt; Quelle: https://doi.org/10.1016/s0166-2236(96)80018-x
- Overlay (Schatten): `{"bcm_eta": 0.05, "bcm_rate": 0.05}`; Schwelle: main >= +3 %
- Messung assoc_abs_err (Seeds [0, 1, 2, 3, 4]): vorher 0.259938, nachher 0.15659, relativ +39.8 %
  - Waechter activation_diversity: 1.0 -> 1.0 (Regression +0.0000, Toleranz 0.05)
- Holdout (Seeds +1000): relativ +39.1 % -> PASS
- Ergebnis: **PASS**; vorschlag (bestaetigt auf Holdout)
- Patch fuer die Aufsicht: H38-20261213-155008.json
- Gelesen: {"tabellen": 0, "verlauf": 8, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.19 s

## Zyklus 17 — 2026-12-13T15:50:09

- Hypothese: H39 (neu): U = EMA(0.3) der Fehlerrate; Lernrate x (1 + 1.5 U); mit Wahrscheinlichkeit 0.1 U wird der Zweitplatzierte gesendet
- Bio-Prinzip: Noradrenerge Unsicherheit (Locus coeruleus; Yu & Dayan 2005): context_uncertainty als Lernraten-Gain und Exploration; Organ: gwt; Quelle: https://doi.org/10.1016/j.neuron.2005.04.026
- Overlay (Schatten): `{"ne_explore": 0.1, "ne_gain": 1.5}`; Schwelle: main >= +3 %
- Messung adapt_retain_acc (Seeds [0, 1, 2, 3, 4]): vorher 0.967222, nachher 0.976111, relativ +0.9 %
  - Waechter stable_acc: 1.0 -> 1.0 (Regression +0.0000, Toleranz 0.02)
  - Waechter adapt_early_acc: 0.803333 -> 0.856667 (Regression -0.0533, Toleranz 0.1)
  - Waechter exploration_rate: 0.0 -> 0.0065 (Regression +0.0065, Toleranz 0.01)
- Ergebnis: **NULL**; NULL -> getestet, nichts uebernommen
- Gelesen: {"tabellen": 0, "verlauf": 8, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.32 s

## Zyklus 18 — 2026-12-13T15:50:09

- Hypothese: H40 (neu): Boost-Update boost += 0.3*(Belohnung - V_Thema), V_Thema = EMA(0.1) der Themen-Ergebnisse (Start 0.5), ersetzt die multiplikative Hoch/Runter-Regel
- Bio-Prinzip: Dopaminerger signierter Vorhersagefehler (Schultz, Dayan & Montague 1997, Science 10.1126/science.275.5306.1593) statt absoluter Salienz; Organ: gwt; Quelle: https://doi.org/10.1126/science.275.5306.1593
- Overlay (Schatten): `{"rpe_lr": 0.3, "rpe_v": 0.1}`; Schwelle: main >= +3 %
- Messung adapt_retain_acc (Seeds [0, 1, 2, 3, 4]): vorher 0.967222, nachher 0.960556, relativ -0.7 %
  - Waechter stable_acc: 1.0 -> 1.0 (Regression +0.0000, Toleranz 0.02)
  - Waechter adapt_early_acc: 0.803333 -> 0.763333 (Regression +0.0400, Toleranz 0.1)
  - Waechter exploration_rate: 0.0 -> 0.0 (Regression +0.0000, Toleranz 0.01)
- Ergebnis: **NULL**; NULL -> getestet, nichts uebernommen
- Gelesen: {"tabellen": 0, "verlauf": 8, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.23 s

## Zyklus 19 — 2026-12-13T15:50:10

- Hypothese: H41 (neu): Nach einem weitergeleiteten (nicht Burst-) Ereignis adapt *= (1 - 0.5): halbe Rueckstellung der Habituation; Thalamus-Code nur gelesen (Burst setzt adapt dort schon auf 0)
- Bio-Prinzip: Dishabituation (Thompson & Spencer 1966; Rankin et al. 2009, Neurobiol. Learn. Mem. 10.1016/j.nlm.2008.09.012): Reiz oder Ereignis stellt die Empfindlichkeit wieder her; Organ: okulus_thalamus; Quelle: https://doi.org/10.1016/j.nlm.2008.09.012
- Overlay (Schatten): `{"dishab_restore": 0.5}`; Schwelle: main >= +3 %
- Messung event_recall (Seeds [0, 1, 2, 3, 4]): vorher 0.482143, nachher 0.544643, relativ +13.0 %
  - Waechter ambient_relay_rate: 0.00144 -> 0.001728 (Regression +0.0003, Toleranz 0.01)
  - Waechter burst_recall: 1.0 -> 1.0 (Regression +0.0000, Toleranz 0.0)
- Holdout (Seeds +1000): relativ +18.6 % -> PASS
- Ergebnis: **PASS**; vorschlag (bestaetigt auf Holdout)
- Patch fuer die Aufsicht: H41-20261213-155010.json
- Gelesen: {"tabellen": 0, "verlauf": 8, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.02 s

## Zyklus 20 — 2026-12-13T15:50:10

- Hypothese: H01 (neu): Kanal sicht_neu: relay_z 3.0->2.5, h_max 0.9->0.95, tau_attack 120->60
- Bio-Prinzip: Habituation (Rankin 2009): staerkere Adaptation erlaubt niedrigere Relay-Schwelle; Organ: okulus_thalamus; Quelle: https://doi.org/10.1016/j.nlm.2008.09.012
- Overlay (Schatten): `{"cfg": {"h_max": 0.95, "relay_z": 2.5, "tau_attack": 60}}`; Schwelle: main >= +3 %
- Messung event_recall (Seeds [0, 1, 2, 3, 4]): vorher 0.833333, nachher 0.979167, relativ +17.5 %
  - Waechter ambient_relay_rate: 0.002827 -> 0.005655 (Regression +0.0028, Toleranz 0.01)
  - Waechter burst_recall: 1.0 -> 1.0 (Regression +0.0000, Toleranz 0.0)
- Holdout (Seeds +1000): relativ +6.4 % -> PASS
- Ergebnis: **PASS**; vorschlag (bestaetigt auf Holdout)
- Patch fuer die Aufsicht: H01-20261213-155010.json
- Gelesen: {"tabellen": 0, "verlauf": 8, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.20 s

## Zyklus 21 — 2026-12-13T15:50:10

- Hypothese: H05 (neu): Boost-Normalisierung je Wort, scale_target 0.6 (neuer Code in learn)
- Bio-Prinzip: Synaptische Skalierung (Turrigiano 2008): Summe der Gewichte je Wort ueber Kandidaten bleibt <= Ziel; Organ: gwt; Quelle: https://doi.org/10.1016/j.cell.2008.10.008
- Overlay (Schatten): `{"scale_target": 0.6}`; Schwelle: main >= +3 %
- Messung adapt_retain_acc (Seeds [0, 1, 2, 3, 4]): vorher 0.967222, nachher 0.972778, relativ +0.6 %
  - Waechter stable_acc: 1.0 -> 1.0 (Regression +0.0000, Toleranz 0.02)
- Ergebnis: **NULL**; NULL -> getestet, nichts uebernommen
- Gelesen: {"tabellen": 0, "verlauf": 8, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.29 s

## Zyklus 22 — 2026-12-13T15:50:11

- Hypothese: H10 (neu): gamma und Neuheitsgewicht per Replay auf Trainings-Episoden waehlen, auf anderen Seeds messen
- Bio-Prinzip: Replay-Konsolidierung im Schlaf: Offline-Fit auf aufgezeichneten Episoden (Overfitted Brain); Organ: eea; Quelle: https://arxiv.org/abs/2007.09560
- Overlay (Schatten): `{"mode": "replay_fit"}`; Schwelle: main >= +3 %
- Messung ignition_f1 (Seeds [0, 1, 2, 3, 4]): vorher 0.498333, nachher 1.0, relativ +100.7 %
  - Waechter recall: 0.533333 -> 1.0 (Regression -0.4667, Toleranz 0.05)
- Holdout (Seeds +1000): relativ +125.8 % -> PASS
- Ergebnis: **PASS**; vorschlag (bestaetigt auf Holdout)
- Patch fuer die Aufsicht: H10-20261213-155011.json
- Gelesen: {"tabellen": 0, "verlauf": 8, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.04 s

## Zyklus 23 — 2026-12-13T15:50:11

- Hypothese: H12 (neu): EPQ-Vektor wird mit Rate 0.3 zu einem langsam nachlaufenden Sollwert (tau 0.01) gezogen
- Bio-Prinzip: Allostase: Sollwert folgt chronischer Last (Zustandsregulierung); Organ: epq; Quelle: https://arxiv.org/abs/2109.06580
- Overlay (Schatten): `{"allo_rate": 0.3, "allo_tau": 0.01}`; Schwelle: main >= +3 %
- Messung sensitivity_in_chronic_load (Seeds [0, 1, 2, 3, 4]): vorher 0.0, nachher 0.368725, relativ +184.4 %
  - Waechter acute_response_pre: 0.290618 -> 0.202803 (Regression +0.0878, Toleranz 0.03)
  - Waechter recovery_abs_P_end: 0.954903 -> 0.624818 (Regression -0.3301, Toleranz 0.05)
- Ergebnis: **HARM** (guard: acute_response_pre); HARM -> getestet, nichts uebernommen
- Gelesen: {"tabellen": 0, "verlauf": 8, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.23 s

## Zyklus 24 — 2026-12-13T15:50:11

- Hypothese: H15 (neu): scale_target 1.0, Code in mgd_gwt.apply_reward (Overlay-Leseschicht)
- Bio-Prinzip: Synaptische Skalierung (Turrigiano 2008): Summe der Boosts je Wort bleibt <= Ziel; Organ: gwt; Quelle: https://doi.org/10.1016/j.cell.2008.10.008
- Overlay (Schatten): `{"scale_target": 1.0}`; Schwelle: main >= +3 %
- Messung adapt_retain_acc (Seeds [0, 1, 2, 3, 4]): vorher 0.967222, nachher 0.967222, relativ +0.0 %
  - Waechter stable_acc: 1.0 -> 1.0 (Regression +0.0000, Toleranz 0.02)
- Ergebnis: **NULL**; NULL -> getestet, nichts uebernommen
- Gelesen: {"tabellen": 0, "verlauf": 8, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.27 s
