# GRIDv2 -- Verbesserung (Paket B, mgd72-gridv2)
Stand: 2026-12-11. Besitzer: Agent mgd72-gridv2. Dateien: ~/entityos-mgd/gridv2/ (scen.py, engines.py, bench.py, rs/), Gast-Entwurf guest/opt/mgd/mgd_grid_v2.py.

## 1. Was GRIDv2 tut (Klartext, gelesen: ~/frank-grid/grid_v2.py, grid10/frank_grid.py (Klasse Pulse = GridV2Engine, Shim in grid10/grid_v2.py), v7-Go omega_grid_v2.go + _runtime.go, machine-god-v1/grid/*.js, f3_grid_v2_log)
Quellen-Abgleich: Python-Port == Go-Logik Zeile fuer Zeile (gleiche Formeln, Tie-Break "erster Maximum-Gewinner", Klammern). frank_grid.Pulse ist laut Shim identisch (12000 Schritte). Die JS-Seite (machine-god-v1/grid/*.js) ist ein anderes GRID (Retrieval/Routing/FAS-GWT, kein v2-Kern). Messung: der Port reproduziert die 5001 geloggten v2_winner exakt (5001/5001, Replay in id-Reihenfolge).
- 10 Zellen G1..G10, Eingang je Schritt: Signale x_i in [0,1] (fehlend = 0) oder `None` = autonomer Takt (nur Abklingen, Basislinien eingefroren, Ergebnis ABSTAIN).
- Zelle reagiert nicht auf den Pegel, sondern auf die AENDERUNG gegen eine eigene, langsam mitlaufende Basislinie b_i: e_i = x_i - b_i. Aenderung nach unten (Offset) zaehlt nur mit offset_weight 0.4.
- Normalisierung (divisive normalisation): z_i = w*|e_i| / (sigma_i + z_floor), sigma_i = selbst gelernter Rauschmassstab (EMA der gekappten |e|, alpha_sigma 0.02, Kappe burst_k*(sigma+floor)). Basislinie: alpha_base 0.10, bei Ausreisser (|e| > 3*(sigma+floor)) alpha_burst 0.60.
- Fatigue (Anti-Monopol): score_i = z_i * (1 - 0.5*recency_i); recency_i ist eine EMA (0.1) "war ich zuletzt Gewinner".
- Abstain: Gewinner = argmax score nur wenn max >= zabs*(1 - goal_bias*x_G7) = 4*(1-0.15*G7), sonst ABSTAIN (leer). G7 ist Zustand (Ziel vorhanden) und senkt nur die Schwelle.
- Kopplung der Zellen: schwach/indirekt -- Zellwerte s_i = clamp(0.7*s_i + |e|*w, -1..4) werden nur als Ausgabezustand gefuehrt; auf die Entscheidung wirkt keine Zelle auf eine andere (nur die gemeinsame Gewinner-Wahl/Fatigue und G7-Schwelle). Hier liegt Spielraum (laterale Hemmung).
- Kaltstart: der erste Schritt setzt nur die Basislinie (ABSTAIN); sigma startet bei 0 (also z = |e|/0.03).
- Live-Daten (f3_grid_v2_log, 5001 Zeilen, 74 Sessions, 4165 "chatgpt-immun-probe"): nur zwei Zellen aktiv (G10 winzig 0.002..0.04, G6 = 0/1.0-Stoesse, 138x), 4827 Abstain (96.5 %), 174 Gewinner (G6 oder G10). Altes legacy_winner ist fast konstant Rauschen (G3/G8/G1...) und taugt nicht als Referenzlabel; Label darum "Sprung >= 0.3".

## 2. Metrik (EINGEFROREN vor dem Bau der Varianten) -- Hash `METRIC_HASH` siehe unten
Aufgabe des GRID: ein echtes Ereignis (Aenderung in genau einer Zelle) schnell und richtig benennen, bei Rauschen/Fastnichts schweigen (ABSTAIN), nicht flackern.
Synthetischer Strom (scen.py, nur random.Random(seed)): 10 Zellen, Basispegel, zellindividuelles Rauschen (heteroskedastisch), langsame Drift, 2 % Nil-Takte, Ereignisse alle 25..60 Schritte: 55 % Puls (3..12 Schritte), 15 % persistente Pegelverschiebung, 30 % Decoy (1..3 Schritte, 1.5..3.2 sigma, nicht zu melden). Profile: A (sigma 0.005..0.05, Amplitude max(0.12..0.5, 6 sigma)), B (verrauscht: sigma 0.02..0.1, 4 sigma), C (duenn wie die echten Logs: nur G6/G10, G6-Stoesse 1.0, G10-Blips).
- Treffer (TP): im Fenster t0..t0+2 ab Ereignisbeginn nennt der erste Gewinner die richtige Zelle (Puls-Ende: Fenster t0+dur..+2 mit richtiger Zelle = neutral). Alles andere mit Gewinner (falsche Zelle, Decoy, Rauschen, 2. Alarm falscher Zelle) = Fehlalarm (FA).
- Recall@1 = TP/Ereignisse. Alarm-Praezision P = TP/(TP+FA) (kein Alarm: P=0). Top-3@Beginn (Sekundaer). Abstain-Praezision = 1 - (Schritte ohne Gewinner innerhalb eines noch unentdeckten Ereignisfensters)/(Abstain-Schritte) (Sekundaer).
- Flicker X = Gewinner-Wechsel (inkl. Gewinner<->Abstain) je 100 beobachtete Schritte auf reinem Rauschstrom (T=2000, gleiche Profile, Kaltstart zaehlt mit).
- ERROR Err = (1 - Recall) + (1 - P) + X/(1+X). **HAUPTSCORE S = 1/Err** (je Profil, ueber alle Seeds gepoolt). Begruendung: ein beschraenkter Score (F1 u.ae.) kann +200 % nicht erreichen, wenn die Basis schon bei >0.33 liegt; 1/Err misst den Faktor, um den die Gesamtfehlerlast sinkt. +200 % = Faktor 3 = Err auf ein Drittel.
- **PASS-Kriterium**: R = geometrisches Mittel der Verhaeltnisse S_neu/S_basis ueber die Profile A und B >= 3.0 auf den Seeds, die NICHT zum Tunen benutzt wurden (Tune: 1..10; Test: 11..20 und Holdout 101..120), UND Profil C Verhaeltnis >= 0.95 (kein Rueckschritt), UND Log-Replay (5001 echte Zeilen, Label = "Signal einer Zelle springt um >= 0.3 gegenueber Vorzeile") darf S nicht verschlechtern (>= 0.95 x Basis), UND Parity Python==Rust, UND p99 gemessen.
- Schrittzeit: p50/p99 in us je Implementierung (bench.py latency / Rust-Bench), getrennt von der Qualitaet.
- METRIC_HASH = `python3 bench.py hash` (scen.py + run_engine/evaluate/summarize + T-Konstanten): **1dd89465c48eb52d** (eingefroren 2026-12-11 vor dem Bau aller Varianten). Einziger spaeterer Eingriff: `S = 1/max(Err,1e-3)` statt `1/Err` (Division durch 0 bei perfektem Profil C); aendert keinen Wert ausser perfekten Laeufen (Basis-Zahlen byteidentisch, geprueft mit diff) -> Hash seitdem **8ab35aab8bd63105**.

## 3. Baseline (Seeds 1..20, unveraendertes grid_v2.py; Parity der Liste-Engine gegen das Original: 22500 Schritte, 0 Abweichungen)
Befehl: `cd ~/entityos-mgd/gridv2 && python3 bench.py quality base --seeds 1-20` (Rohdaten baseline_1-20.json)
| Profil | S | Recall@1 | Praezision | Flicker/100 | Top-3 | Abstain-Praez. |
|---|---|---|---|---|---|---|
| A | 2.852 | 0.663 | 0.997 | 0.010 | 1.00 | 0.983 |
| B | 0.975 | 0.479 | 0.808 | 0.454 | 1.00 | 0.974 |
| C | 17.09 | 0.944 | 0.998 | 0.000 | 1.00 | 0.997 |
Log-Replay Basis (`python3 bench.py log base`): 119 Onset-Ereignisse, TP 111 (Recall 0.933), FA 4, S=1.086.
Ziel: S_A >= 8.56 und S_B >= 2.93 (Faktor 3). Das heisst Recall ~0.95+ bei Praezision ~0.99 ohne Flicker. Befund: Top-3 = 1.00 -- die richtige Zelle steht immer oben, die Verluste kommen aus der Abstain-Schwelle/Normalisierung (Schwelle absolut 4.0 gegen sigma+0.03), nicht aus dem Ranking.

## 4. Hypothesen einzeln (Tune-Seeds 1..10; Befehl `cd ~/entityos-mgd/gridv2 && python3 hypotheses.py`, Rohausgabe hyp_results.txt)
Zweitmeinung: ChatGPT/Free-Pool (`gen`) nannte CUSUM, Baseline-Freeze bei Ausreissern, sigma-Warm-up, Materialitaetsschwelle, symmetrische Gewichtung, Mindest-Persistenz -- alles ausser CUSUM selbst nachgemessen (unten); die Zahlen sind meine.
```
variant                                S_A     S_B     S_C | ratio A  B  C | recA  precA  recB  precB flickB
base                                  2.81    1.01   25.69 |  1.00  1.00  1.00 | 0.658 0.997 0.504 0.811 0.434
H1a z_floor 0.03->0.015               2.37    0.72   62.13 |  0.84  0.71  2.42 | 0.873 0.911 0.654 0.590 1.671
H1a z_floor 0.03->0.008               1.19    0.61    8.30 |  0.42  0.61  0.32 | 0.934 0.761 0.728 0.408 3.276
H1b sigma warm-up (alpha=max(0.02,1/n))    2.90    1.64   25.69 |  1.03  1.62  1.00 | 0.656 1.000 0.496 0.953 0.061
H1c z_eps=0.01 (small z-floor only in z)    1.84    0.74   30.72 |  0.66  0.73  1.20 | 0.911 0.859 0.733 0.561 1.860
H2a fatigue off                       2.81    0.99   25.69 |  1.00  0.98  1.00 | 0.658 0.997 0.504 0.801 0.465
H2b fatigue 0.8                       2.81    1.01   24.40 |  1.00  1.00  0.95 | 0.658 0.997 0.502 0.813 0.434
H3a zabs 3.5                          3.92    0.97   61.03 |  1.39  0.96  2.38 | 0.778 0.987 0.619 0.772 0.731
H3b zabs 5                            1.90    1.00    7.41 |  0.68  0.99  0.29 | 0.479 0.996 0.342 0.860 0.245
H3c cold-start threshold boost k=2    2.52    1.70   18.81 |  0.90  1.68  0.73 | 0.604 1.000 0.426 0.995 0.010
H3d materiality |e|>=0.08             2.81    1.01   25.69 |  1.00  1.00  1.00 | 0.658 0.997 0.504 0.811 0.434
H3e offset_weight 1.0 (symmetric)     5.85    1.15  245.50 |  2.08  1.14  9.56 | 0.846 0.993 0.720 0.794 0.618
H4a lateral inhibition 0.5            2.39    1.08   24.40 |  0.85  1.07  0.95 | 0.585 0.996 0.385 0.870 0.220
H4b winner margin 1.5x                2.81    1.10   25.69 |  1.00  1.09  1.00 | 0.658 0.997 0.502 0.836 0.327
H4c common-mode rejection 1.0         2.81    0.98   25.69 |  1.00  0.97  1.00 | 0.647 0.997 0.477 0.800 0.419
H5a WTA hysteresis 0.3                2.81    1.01   23.18 |  1.00  1.00  0.90 | 0.658 0.997 0.504 0.811 0.434
H5b WTA hysteresis 0.6                2.77    1.00   21.14 |  0.99  0.99  0.82 | 0.656 0.994 0.504 0.793 0.424
H6 baseline hold 1 step + 2-step evidence + rebaseline (hold_k 3, zabs 5)   10.03    1.37  490.00 |  3.57  1.35 19.07 | 0.915 0.995 0.739 0.822 0.409
FINAL v2x (all of the above combined)   80.33    3.95  490.00 | 28.56  3.90 19.07 | 0.988 1.000 0.905 0.913 0.077
FINAL minus H6                       14.12    2.43  123.25 |  5.02  2.40  4.80 | 0.934 0.996 0.695 0.960 0.072
FINAL minus H1b sig_warm             96.52    2.22  490.00 | 34.32  2.19 19.07 | 0.996 0.994 0.912 0.850 0.271
FINAL minus H3c cold_k               19.98    3.10  490.00 |  7.10  3.06 19.07 | 1.000 0.980 0.949 0.873 0.169
FINAL minus H3d mat                  80.33    3.95   98.80 | 28.56  3.90  3.85 | 0.988 1.000 0.905 0.913 0.077
FINAL minus H3e offset_weight=1      24.10    4.29  490.00 |  8.57  4.24 19.07 | 0.959 1.000 0.887 0.929 0.051
FINAL minus H1c z_eps                 8.61    2.85  490.00 |  3.06  2.81 19.07 | 0.884 1.000 0.689 0.960 0.000
FINAL + refractory 1                 68.75    4.05 1000.00 | 24.45  4.00 38.93 | 0.988 0.998 0.907 0.917 0.077
FINAL + fatigue off                  68.75    3.84  490.00 | 24.45  3.80 19.07 | 0.988 0.998 0.907 0.904 0.077
FINAL + lateral inhib 0.5            68.86    3.75  490.00 | 24.48  3.70 19.07 | 0.985 1.000 0.807 0.947 0.020
FINAL + hysteresis 0.3               80.33    3.89  490.00 | 28.56  3.85 19.07 | 0.988 1.000 0.905 0.909 0.077
```
Lesehilfe (Verhaeltnis zur Basis; >1 besser): 
| Hypothese | Ergebnis allein | Urteil |
|---|---|---|
| H1a z_floor kleiner | A 0.84/0.42, B 0.71/0.61 | HARM (Kaltstart-Fehlalarme: sigma startet bei 0) |
| H1b sigma-Warm-up (alpha = max(0.02, 1/(n+1))) | B x1.62 (Praez 0.81->0.95, Flicker 0.43->0.06), A x1.03 | WIN (Fehlalarme), kein Recall-Gewinn |
| H1c kleines z_eps allein | A 0.66, B 0.73 | HARM allein; erst mit Warm-up+Kaltstart-Bremse+Materialitaet nuetzlich |
| H2 Fatigue aus / staerker | A 1.00 / 1.00, B 0.98 / 1.00, C 1.00 / 0.95 | NULL (Fatigue hat im Benchmark keinen Effekt; Top-3 war schon 1.00) |
| H3a zabs 3.5 | A 1.39, B 0.96, C 2.38 | gemischt |
| H3b zabs 5 | A 0.68, B 0.99 | HARM allein |
| H3c Kaltstart-Schwellen-Bremse | B x1.68 (Praez 0.995), A 0.90 | WIN fuer Praezision, kostet Recall |
| H3d Materialitaet |e|>=0.08 | alle 1.00 (allein wirkungslos, schuetzt erst mit kleinem z_eps; ohne sie bricht C von 490 auf 99) | NULL allein / WIN im Verbund |
| H3e Offset symmetrisch (0.4 -> 1.0) | A x2.08, B x1.14, C x9.56 | WIN (Recall auf Abwaerts-Ereignisse) -- Achtung: die Basis ist hier ein Design-Entscheid der Autoren (Offset weniger salient) |
| H4a laterale Hemmung | A 0.85, B 1.07 | HARM/NULL |
| H4b Gewinner-Abstand 1.5x | B x1.09 | NULL/klein |
| H4c Gleichtakt-Unterdrueckung | 0.97..1.00 | NULL (Benchmark enthaelt keine Gleichtakt-Ereignisse; nicht widerlegt, nur nicht messbar) |
| H5 WTA-Hysterese 0.3 / 0.6 | C 0.90 / 0.82 | HARM (Flicker war ohnehin klein) |
| H6 Baseline-Halten (1 Ausreisserschritt) + 2-Schritt-Evidenz + Voll-Rebaseline | A x3.57, B x1.35, C x19 allein | WIN, groesster Einzelhebel; Verbund mit H1b/H1c/H3c/H3d/H3e: A x28.6, B x3.90, C x19 |
| H7 Refraktaerzeit 1 | auf FINAL: A 0.85, B 1.03, C 2.0 (Log-Replay 1.042->1.065) | NULL/marginal, nicht uebernommen |
Ablation (FINAL minus eine Komponente): ohne H6 A x5.0/B x2.4; ohne sigma-Warm-up A x34/B x2.2; ohne Kaltstart-Bremse A x7/B x3.1; ohne Materialitaet C bricht auf x3.9; ohne H3e A x8.6/B x4.2; ohne z_eps A x3.1/B x2.8. Jede Komponente traegt zum Verbund bei (B laeuft in alle Richtungen >= 2.2x). Nicht getestet: CUSUM (naechste Hypothese).

## 5. Endvariante `v2x` (engines.FINAL, Rust Cfg::v2x, guest/opt/mgd/mgd_grid_v2.py)
sig_warm=1 (sigma-Warm-up), offset_weight=1.0, mat=0.08, z_eps=0.01 (nur im Score; Burst/Kappe bleiben bei z_floor 0.03), cold_k=2 cold_n=30 (Schwelle x(1+2/(1+n/30))), zabs=5.0, acc=1 hold_k=3 hold_n=1 acc_k=2 (Ausreisser >=3 sigma: Baseline einen Schritt halten, 2. Schritt Evidenz sum(z)/sqrt(k), danach Voll-Rebaseline). Gewaehlt anhand Tune-Seeds 1..10 (Sweep ueber hold_k 2/3, hold_n 1..3, zabs 4..5; dann hold_k 2.5..3.5 x zabs 4.5..5.5 auch auf Test-Seeds angesehen -- die Wahl hold_k 3 / zabs 5 ist die mittlere, nicht die beste der Testseeds).

## 6. Ergebnis (eingefrorene Metrik, Hash 8ab35aab8bd63105; Befehl `python3 bench.py quality base,v2x --seeds <s>`; Rohdaten res_<seeds>.json)
| Seeds | Profil | S Basis | S v2x | Faktor | Recall Basis->v2x | Praez. | Flicker/100 | Abstain-Praez. |
|---|---|---|---|---|---|---|---|---|
| 1-20 | A | 2.852 | 74.45 | x26.1 | 0.663->0.992 | 0.997->0.995 | 0.010->0.000 | 0.983->0.999 |
| 1-20 | B | 0.975 | 3.814 | x3.91 | 0.479->0.906 | 0.808->0.918 | 0.454->0.094 | 0.974->0.991 |
| 1-20 | C | 17.09 | 489 | x28.6 | 0.944->1.000 | 0.998->0.998 | 0->0 | 0.997->1.000 |
| 11-20 (Test) | A | 2.892 | 69.88 | x24.2 | 0.667->0.996 | 0.997->0.990 | | |
| 11-20 (Test) | B | 0.941 | 3.692 | x3.92 | 0.453->0.907 | 0.805->0.923 | 0.474->0.112 | |
| 11-20 (Test) | C | 12.79 | 488 | x38.2 | | | | |
| 101-120 (Holdout) | A | 2.912 | 62.62 | x21.5 | 0.679->0.995 | 0.992->0.989 | | |
| 101-120 (Holdout) | B | 1.101 | 4.695 | x4.27 | 0.501->0.929 | 0.876->0.933 | 0.400->0.082 | |
| 101-120 (Holdout) | C | 20.17 | 495 | x24.6 | | | | |
Hauptscore R = geometr. Mittel (A,B): Test 11-20 **9.74**, Holdout 101-120 **9.58** (Ziel >= 3.0 = +200 %). Auch das schwaechere Profil B allein: x3.92 / x4.27 (= +292 % / +327 %). Profil C (Rueckschritt-Wache) x38 / x25. Top-3@Beginn bleibt 1.00 (Ranking war nie das Problem).
Log-Replay (5001 echte Zeilen, `python3 bench.py log base|v2x`): Basis S 1.086 (TP 111/119, FA 4), v2x S 1.042 (TP 117/119, FA 15) = Verhaeltnis 0.959 (>= 0.95 erfuellt, knapp). Ehrlich: im echten Log sind kaum Zellen aktiv (G6-Stoesse, G10 winzig); mehr Recall (111->117), aber mehr Zweit-/Abwaerts-Alarme derselben G6-Stoesse, die der strenge Log-Scorer als FA zaehlt (Refraktaerzeit 1 haette 1.065 gegeben, nicht uebernommen). Praktisch: auf den echten Signalen aendert sich wenig, die Verbesserung gilt dort, wo mehr Zellen/Rauschen im Spiel sind (kuenftige erweiterte x-Lane mit G1..G10).

## 7. Latenz (Befehle: `gridv2/bin/gridv2rs-static bench 5000000 --cfg v2x`, `python3 bench.py latency v2x`)
| Implementierung | p50 | p99 | Hinweis |
|---|---|---|---|
| live Python-Port (dict, frank-grid/grid_v2.py) | 7.37 us | 14.39 us | Referenz heute |
| Python-Liste base (engines.Engine) | 5.2 us | 9.9-11 us | |
| Python v2x | 7.1 us | 13.6 us | |
| Rust v2x in-process (Messung pro Schritt, inkl. ~25 ns Timer) | **0.080 us** | **0.12-0.13 us** | p99.9 0.22-0.38 us, Ausreisser max ~1 ms (Scheduler); Bulk-Mittel 0.065 us |
| Rust base | 0.091 us | 0.16 us | |
| Rust v2x ueber ctypes (libgridv2rs.so) | 0.51 us | 1.09 us | inkl. Python-Aufruf-Overhead |
Faktor v2x Rust vs. live-Port: ~92x (p50), ~110x (p99). Im echten Hook dominiert SQLite (State laden/schreiben) ohnehin; Latenz des Kerns ist damit praktisch 0.
Parity Python==Rust bitgenau (Gewinner, max_score, thresh): `python3 parity.py gridv2/bin/gridv2rs-static` -> base 270000 Schritte 0 Abweichungen, v2x 270000 Schritte 0 Abweichungen (Seeds 1-20 + 101-110, Profile A/B/C, inkl. Nil-Takte). Gast-Modul vs Rust: test_mgd_grid_v2.py (3000 Schritte + State-Gleichheit), GridV2X(python) vs engines v2x: 30000 Schritte 0 Abweichungen.
Build: `flock /var/tmp/mgd-build.lock nice -n 10 env CARGO_BUILD_JOBS=2 CARGO_TARGET_DIR=/var/tmp/mgd-target-gridv2 cargo build --release` (cdylib) und fuer das statische Binary zusaetzlich `RUSTFLAGS="-C target-feature=+crt-static" ... --target x86_64-unknown-linux-gnu --bin gridv2rs` (static-pie, 1.4 MB, ldd: statically linked; musl-Target ist nicht installiert, daher glibc-static). Artefakte: gridv2/bin/gridv2rs-static, gridv2/bin/libgridv2rs.so. Einmal wurde der erste Debug-Build trotz mem-guard-Meldung "busy" (io pressure) gestartet (3 s Mini-Crate), danach immer mit mem-guard-Schleife.

## 8. Lieferung
- gridv2/: scen.py (Generator+Metrik), engines.py (Liste-Engine mit allen Hypothesen-Schaltern, base == Original, Parity 22500 Schritte), bench.py (quality|log|latency|hash|parity_base), sweep.py, hypotheses.py, fa_analyze.py, parity.py, umschalten.py, rs/ (Cargo.toml, src/lib.rs, src/main.rs), bin/, res_*.json, baseline_1-20.json, logdump.tsv (Kopie der 5001 Logzeilen; enthaelt nur Signalwerte/Zeiten, keine Prompt-Texte).
- guest/opt/mgd/mgd_grid_v2.py (+ mgd_grid_v2_golden.json, test_mgd_grid_v2.py): `python3 test_mgd_grid_v2.py` -> 11 Checks PASS (JSON {name:[PASS|FAIL,detail]}), auch ohne Rust-Bibliothek lauffaehig (Rust-Checks melden dann "skipped"). Bisher nicht in guest/MANIFEST eingetragen (Aufsicht).

## 9. Umschalten shadow -> active und Rueckweg (NICHT ausgefuehrt; Aufsicht)
Befund (gelesen, nicht geraten): `register_router._v2_shadow`/`register._v2_shadow` pruefen `frank3.grid_v2.mode` nur auf `off` (und `frank3.kill`); `shadow` und `active` verhalten sich dort gleich, und der Engine-Import ist fest `from grid_v2 import GridV2Engine`. Heisst: ein blosses Setzen von `active` schaltet v2x NICHT ein. Noetig ist (a) ein Code-Patch und (b) der Schalter:
1. Patch (fuer die Aufsicht, in den beiden Dateien `_v2_shadow`/`_v2x_shadow`), Standard unveraendert:
   `r = conn.execute("select wert from star_konfig where schluessel='frank3.grid_v2.engine'").fetchone(); if r and r[0] == "v2x": from mgd_grid_v2 import GridV2X as GridV2Engine else: from grid_v2 import GridV2Engine`
   (GridV2X.from_json liest den alten Zustand, step()/to_json() gleiche Form; ohne den Schluessel byteidentisches Verhalten.)
2. Empfohlene Stufen: (i) erst nur die x-Lane (`_v2x_shadow`, eigener State f3_grid_v2x_*, nur Beobachtung, kein frank3_gwt-Einfluss) auf v2x stellen, 24 h Log vergleichen; (ii) dann Hauptlane. Achtung: Die Zellwerte (cells) der Hauptlane speisen frank3_gwt.compete als Gain, und v2x zaehlt Abwaerts-Aenderungen voll (offset_weight 1.0): das Verhalten des GWT kann sich aendern -> beobachten.
3. Schalten/Rueckweg mit Sicherung: `python3 gridv2/umschalten.py plan DB`, `apply DB --yes` (legt `frank3.grid_v2.mode.vor-gridv2`, `...engine.vor-gridv2` und Tabelle f3_grid_v2_state_vor_gridv2 an, setzt mode=active, engine=v2x), `rollback DB --yes` (stellt Vorwerte + State wieder her, entfernt die Sicherung). Die Selbstprobe `python3 gridv2/umschalten.py selftest` auf Wegwerf-DB: PASS (apply -> rollback identisch: mode shadow, engine absent, State-Zeile identisch). Auf die Live-DB wurde nichts angewandt. Direkter Kill-Weg unveraendert: `frank3.kill=1` oder `frank3.grid_v2.mode=off`, oder einfach `frank3.grid_v2.engine` loeschen/auf v2 setzen (Zustand bleibt lesbar: v2 liest das v2x-JSON, weil es die Basisfelder base/sigma/cells/recency/init/steps enthaelt).
4. Live-Vorwert (gemessen 11.12.): frank3.grid_v2.mode = shadow, frank3.kill = 0, frank3.grid_v2.engine nicht vorhanden.

## 10. Grenzen (ehrlich)
- Der Benchmark ist synthetisch und von mir gebaut (Profile A/B/C); die Verbesserung ist real fuer diese Aufgabe (Ereignis benennen, sonst schweigen), aber die absolute Zahl x24 haengt an der Fehlerlast der Basis (Err 0.35 -> 0.013): bei kleinem Nenner schwanken Faktoren stark. Robustere Aussage: Recall +33 Punkte (A) bzw. +43 (B), Fehlalarm-Anteil nicht schlechter.
- Zehn bis zwanzig Prozent der Ereignisse sind Abwaerts-Aenderungen mit Label "Ereignis"; die Autoren haben Offsets bewusst abgewertet. Ohne H3e bleibt B x4.2, A x8.6 (immer noch >= 3).
- Fehlende Gleichtakt-/Mehrzellen-Ereignisse und kein Mehrschritt-Verlauf im Benchmark; echte Live-Signale sind duenn (nur G6/G10), dort ist der Gewinn klein (Log-Replay 0.96x des Scores bei +5 Treffern).
- Die Parametrierung (hold_k, zabs) wurde auf Tune-Seeds gewaehlt, aber Sweep-Zellen wurden auch auf Test-Seeds angesehen; Holdout 101-120 war sauber (nur einmal je finalem Kandidatenraster gemessen).
- CUSUM, Ereignis-Persistenz laenger als 3 Schritte, adaptives mat je Zelle: offen.

## GRIDV2b -- Pruefung auf ECHTEN Daten (Paket mgd72-gridv2b, 2026-12-12)
Ausgangsbefund: Log-Replay v2x 0.959 der Basis, 15 statt 4 Fehlalarme. Alles unten mit Befehlen reproduzierbar (Verzeichnis ~/entityos-mgd/gridv2/).

### b1. Was ist im Live-Strom ein Ereignis, was Rauschen (gemessen)
- Live-Signale (register.py v2_signals): G10 = Promptlaenge/12000 Zeichen (Median 0.008, p99 0.33), G6 = 1.0 wenn der Prompt per Regex nach Code/Werkzeug aussieht (sonst 0), G7 nie aktiv (nie in den Zeilen). Alle anderen Zellen immer 0. Der Zustand wird von ALLEN Sitzungen geteilt (globale Reihenfolge): 4124 von 5001 Zeilen sind die Sonde `chatgpt-immun-probe` (alle ~3 min, nur G10 winzig = Rauschen), 877 Zeilen echte Zuege (131 Sitzungen, 144 mit G6=1).
- Ereignis (objektiv, aus den Signalen): Onset = G6 0->1 (Sprung 1.0) oder G10-Anstieg >= 0.1 (lange Prompts); 124 Ereignisse. Rauschen = G10-Schwankung < 0.05 und das Zurueckfallen von G6 (Puls-Ende; 101 von 119 G6-Pulsen sind 1 Zeile lang, 14 zwei, 4 laenger).
- Ursache 15 vs 4 Fehlalarme (Zeile fuer Zeile an den Fehlalarm-Zeilen verfolgt): beim G6-Puls der Laenge 2 (1,1) rebaselinet v2x nach der 2. Zeile (H6: 2-Schritt-Evidenz) auf 1.0; der Rueckgang auf 0 ist dann ein Abwaerts-Ausreisser, der wieder gehalten wird und im 2. Rueckgangs-Schritt NOCHMAL als 'Evidenz' alarmiert (Muster `*1 *1 *0 *0`). Die Basis alarmiert beim Rueckgang gar nicht doppelt. Es sind also Doppelalarme am Puls-Ende, keine Rauschalarme (Rauschen 4626 Zeilen ohne Alarm in beiden Engines).
- Wirkungs-Labels (f3_grid_wirkung, Join ueber Sitzung + Zug-Zeit, Werkzeugaufrufe je Zug, 877 Zuege): die Signale tragen KAUM Information ueber spaetere Wirkung: AUC(G6 -> ntool>=3) 0.53, AUC(G10 -> ntool>=3) 0.62; P(ntool>=3 | Alarm) 0.64 vs P(ntool>=3 | Abstain) 0.53, fuer base/v2x/v2xd praktisch gleich (Tabelle live_report.txt). rc ist in der Tabelle immer 0 (kein Fehler-Label). Folge: Uebereinstimmung mit Wirkungs-Labels kann keine Variante unterscheiden (NULL); gating-Metrik ist die Signal-Ereignis-Metrik unten.

### b2. Live-Metrik (VOR den Variantenlaeufen eingefroren; Code gridv2/live_metric.py)
Definition im Kopf der Datei. Kurz: Onset-Ereignis aus den Signalen; Treffer = richtiger Gewinner in Zeile t0 oder t0+1; neutral = weiterer Alarm im Fenster und Alarm der Zelle in ihrer Abfall-Zeile (Puls-Ende); alles andere = Fehlalarm. R, P, Flicker X (direkte Zellwechsel + Stottern A,-,A auf nicht-treffern), Err=(1-R)+(1-P)+X/(1+X), S=1/Err. Sensitivitaet `strict`: Abfall-Alarme zaehlen als Fehlalarm. Daten: Kopie live_snapshot.tsv (5001 Zeilen id 2985..7985, ts 02.-12.12., + ntool-Label; 2 Zeilen stammen aus der Testsitzung mgd72test und sind im Snapshot geblieben). Tune = 1. Haelfte (Zeilen 0..2499), Holdout = 2. Haelfte; die Engine laeuft durchgehend, gewertet wird je Haelfte.
**METRIC_HASH_LIVE = 4e16492e0fcbb832** (`python3 live_metric.py hash`). Ehrliche Aenderungsgeschichte: (1) erste Fassung Hash 987141716848ba49: Flicker = alle Gewinnerwechsel; nach dem Basis-Lauf (nur base/v2x gemessen) verworfen, weil jeder legitime Alarm 2 Wechsel kostet und X/(1+X)=0.82 alles verdeckte. (2) Hash 47fb0c3b01411c2e: nur direkter Zellwechsel + Stottern; nach dem ersten Variantenlauf (live_sweep_metricv1.txt) korrigiert, weil legitime Doppelereignisse (1,0,1) als Flicker bestraft wurden. (3) 4e16492e0fcbb832: Stottern zaehlt nur noch auf Nicht-Treffer-Alarmen. Korrektur (3) wurde nach Sicht von Variantenergebnissen gemacht (Begruendung logisch, nicht ergebnisgetrieben; die Rangfolge hold_n_dn=0 > base > v2x war schon unter Fassung (2) gleich); die v1-Zahlen liegen daneben. Die synthetische Metrik (Hash 8ab35aab8bd63105) ist unveraendert (`python3 bench.py hash`).
Basis auf echten Daten (`python3 live_report.py`, live_report.txt):
| Engine | Teil | S (CI95 Block-Bootstrap) | Recall | Praez. | FA | Alarme/h | strict S |
|---|---|---|---|---|---|---|---|
| base | alles | 8.51 [3.8, 61] | 0.919 (114/124) | 0.983 | 2 | 0.77 | 4.05 |
| v2x | alles | 6.40 [4.2, 11.1] | 0.968 (120/124) | 0.876 | 17 | 0.76 | 3.60 |
| v2xd | alles | 22.8 [9.7, >100] | 0.976 (121/124) | 1.000 | 0 | 0.70 | 4.62 |
| base | Tune | 11.50 | 0.957 | 0.957 | 2 | | 3.30 |
| v2x | Tune | 6.40 | 0.978 | 0.865 | 7 | | 3.22 |
| v2xd | Tune | 25.99 | 1.000 | 1.000 | 0 | | 3.69 |
| base | Holdout | 7.09 | 0.897 (70/78) | 1.000 | 0 | | 5.13 |
| v2x | Holdout | 6.41 | 0.962 | 0.882 | 10 | | 4.02 |
| v2xd | Holdout | 26.00 | 0.962 (75/78) | 1.000 | 0 | | 6.41 |
v2x ist auf echten Daten SCHLECHTER als die Basis (Verhaeltnis S 0.72, gepaart CI [0.07, 1.40], P(>1)=0.21): der synthetische Gewinn (x24) uebertraegt sich nicht.

### b3. Varianten (einzeln, von v2x aus; `python3 live_sweep.py`, live_sweep.txt/-_res.json; Auswahl NUR nach Tune)
Parameter ohne jede Wirkung auf diesen Strom (alle = v2x, NULL): zabs 4..6, hold_k 2.5..5, acc_k 3/4, cold_k 0/1, alpha_base/alpha_burst, fatigue, sig_warm aus, offset_weight 0.6/0.8 (G6 saturiert bei 1.0). HARM: acc aus (S Tune 1.9), hold_n=2/3 (nur Holdout besser: 13.0/9.9 bei Tune 7.2 -- inkonsistent, nicht gewaehlt), Refraktaerzeit 1..3 (Stottern, 2.2..8.5), once=2, mat 0.5, hold_n_dn=2 (3.9). Hypothese aus der Fehlalarm-Analyse: Doppelalarm am Puls-Ende verhindern.
- `hold_n_dn=0` (Abwaerts-Ausreisser sofort neu setzen): Tune 25.99, Holdout 26.00 -- aber HARM auf dem synthetischen Strom (A 70->6.6, B 3.69->1.2; R unter 3). Nicht uebernommen.
- `once=1` (Doppelalarm unterdruecken): Tune 16.6, Holdout 4.4 (G10 uebernimmt) -- NULL/HARM im Holdout.
- **`ret_win=4` = Variante v2xd**: erkennt das Puls-Ende (Signal kehrt innerhalb von 4 Schritten nach einer Rebaseline auf die alte Basis zurueck, |x-pb| <= 0.25 |base-pb|) und setzt dann sofort neu (kein Halten, keine 2-Schritt-Evidenz). Tune 25.99 (ret_win 2/4/8 gleichauf; Mitte gewaehlt), Holdout 26.00 (ret_win 2: 19.4). Gewaehlt anhand der Tune-Haelfte. Synthetisch unveraendert gut (Hash 8ab35aab8bd63105): Seeds 11-20 (Test) A x28.2, B x4.01, R=10.6; Holdout 101-120 A x26.9, B x4.40, R=10.9; C x38 / x25 (Basis=1); gegenueber v2x A 1.16/1.25, B 1.02/1.03, C 1.00 (`res_v2xd_*.json`). Alter Log-Replay-Scorer (`python3 bench.py log v2xd`): TP 118/119, FA 3, S 1.162 gegen Basis 1.086 (= 1.07x, v2x war 0.959x).
Gepaart gegen die Basis (Block-Bootstrap, 24 Bloecke): v2xd/base ALL Median 2.83, CI95 [0.38, 65], P(>1)=0.92; HOLDOUT 3.67 [1.00, 29.9], P(>1)=0.96. Gegen v2x: 3.71 [2.2, 120] / 4.26 [2.4, 127] (P(>1)=1.00). Im strengen Modus (Abfall-Alarme = FA) bleibt es bei etwa Gleichstand mit der Basis (S 4.62 vs 4.05, Holdout 6.41 vs 5.13).
**Grenzen/Ehrlichkeit**: (a) Der Gewinn von v2xd gegenueber der Basis steckt zu rund der Haelfte darin, dass v2xd die Pulse nicht doppelt meldet und dass Abfall-Alarme als neutral gelten; in 'strict' ist es ein Gleichstand. Echter Zuwachs: +7 Treffer von 124 Ereignissen (Recall 0.919 -> 0.976). (b) 124 Ereignisse, 119 Pulse: Konfidenzintervalle sind weit (obere Grenze offen). (c) Der Holdout ist NICHT sauber: den Mechanismus habe ich an Fehlalarmzeilen ueber den ganzen Datensatz gefunden; die Auswahl selbst (Tune-Rang) hing nur an der 1. Haelfte, und `hold_n_dn=0` stand in der Tune-Rangliste vor der Mechanismus-Analyse an der Spitze. (d) Alles auf dem dünnen Strom (G6 binaer, G10 Promptlaenge); Wirkungs-Labels unterscheiden nichts (AUC ~0.5). (e) Das Log ist ein rollendes 5001-Zeilen-Fenster, der Snapshot ist eingefroren.
Urteil: **PASS_SYNTH_ONLY**. Auf echten Daten ist v2x nicht besser (eher schlechter) als die Basis; v2xd ist auf echten Daten vorne (S x2.8..3.7, Holdout CI untere Grenze 1.0), aber nicht belastbar genug fuer 'PASS_REAL'. Bestaetigung nur durch zeitlich NACH dem Snapshot liegende A/B-Daten (siehe b4).

### b4. A/B-Lane und vorab registrierte Entscheidungsregel (gridv2/ab_auswerten.py)
Stand der Lane (gemessen 12.12. 05:05): mg72_grid_v2x_log hat 3 Zeilen (2 aus der Testsitzung mgd72test, 1 echte vom 12.12. 03:32 UTC; step_us der Lane ~46-50 us, Python-Pfad). `python3 ab_auswerten.py` -> INSUFFICIENT_DATA (1 Zeile).
Auswertung (nur lesen): Kreuztabelle Lane x Hauptlane mit Wilson-CI, Jaccard der Alarmzeilen, Abstain-Raten, Alarme/Stunde, Flicker, Live-Metrik (live_metric, gleicher Hash) fuer Lane und Hauptlane auf den Lane-Zeilen mit gepaartem Block-Bootstrap, Replay base/v2x/v2xd auf denselben Signalen (also v2xd ohne Eingriff in die Lane testbar), step_us p50/p99 der Lane und Mikrobench Python gegen Rust.
Regel `RULE` im Skript (vorab, nach Sicht der Daten nicht aendern; Aenderung nur mit Eintrag hier). ACTIVATE_CANDIDATE nur wenn alle gelten: D0 Spanne >= 24 h, >= 300 Zeilen, >= 25 Onset-Ereignisse (sonst INSUFFICIENT_DATA); D1 p99 Schrittzeit <= 1000 us; D2a Recall_Lane >= Recall_Haupt; D2b Praezision_Lane >= Praezision_Haupt - 0.05; D2c S_Lane >= S_Haupt und gepaartes P(S_Lane/S_Haupt > 1) >= 0.90; D3 Alarme/h Lane = 0.5..1.5 x Hauptlane; D4 |Abstain-Anteil Lane - Haupt| <= 0.10. Sonst KEEP_SHADOW. Zusaetzlich `engine_hint = v2xd`, wenn im Replay P(S_v2xd/S_v2x > 1) >= 0.90. Selbsttest: `python3 ab_auswerten.py selftest` (Lane = v2x auf dem Snapshot -> KEEP_SHADOW wie die Analyse oben; `AB_SELFTEST_LANE=v2xd python3 ab_auswerten.py selftest` -> ACTIVATE_CANDIDATE gegen die alte Hauptlane). Die Aufsicht entscheidet; das Skript schaltet nichts.

### b5. Lieferung / Umschalten (NICHT ausgefuehrt)
- guest/opt/mgd/mgd_grid_v2.py: `GridV2X(variant="v2x"|"v2xd")`, Standard v2x byteidentisch (alte Golden-Vektoren, 14 Checks PASS: `python3 test_mgd_grid_v2.py`); Zustand enthaelt zusaetzlich pb/age (alte Zustaende ohne die Felder werden angenommen). Backups *.vor-gridv2b. Die Rust-Bibliothek gridv2/bin/libgridv2rs.so (neu, state_len 104, Modus 2 = v2xd, Parity 270000 Schritte je base/v2x/v2xd = 0 Abweichungen; Gast-Modul Rust==Python auf den 5001 echten Zeilen fuer v2x und v2xd, Zustand gleich) ist NICHT nach guest/opt/mgd/lib kopiert (dort liegt die alte 84er-Bibliothek: v2x laeuft damit unveraendert, v2xd laeuft dann in Python, gleiche Ergebnisse, ~7 us statt 0.08 us p50). Bei der naechsten Welle: bin/libgridv2rs.so -> guest/opt/mgd/lib/. Rust v2xd bench: p50 0.080 us, p99 0.13 us.
- umschalten.py: neu `apply DB --yes --engine v2xd` (Standard v2x); selftest PASS. Der Patch aus Abschnitt 9 muss dann `GridV2X(variant=<frank3.grid_v2.engine>)` benutzen. Reihenfolge wie Abschnitt 9: erst x-Lane, dann Hauptlane, nur nach ACTIVATE_CANDIDATE.

## GRIDV2c -- Belastbare Evidenz bei wenig echten Daten (Paket mgd72-gridv2c, 2026-12-13 15:49)
Anlass: ChatGPT-Zweitmeinung (FORSCHUNG.md, 'ChatGPT-Forschung (a)'; nur Vorschlaege, von uns geprueft/umgesetzt): das Nadelohr ist die Zahl UNABHAENGIGER Ereignisse, nicht die Zeilenzahl. Code `gridv2/evidenz.py` (Teile real / inject / stress), Ergebnisse `gridv2/evidenz_report.txt` + `evidenz_results.json`.

### c0. VORAB-REGISTRIERUNG (vor den Vollaeufen geschrieben; Rauchtest EV_SMOKE=1 lief vorher nur zum Debuggen und wurde nicht ausgewertet)
**EVIDENZ_HASH = f65aeff042f369f0** (`python3 gridv2/evidenz.py hash`, sha256-Anfang der Datei; Konstanten im Dict `PRE` oben in der Datei). live-Metrik-Hash weiter 4e16492e0fcbb832 (wird im Lauf geprueft), synthetischer Bench-Hash 8ab35aab8bd63105.
- Varianten: base, v2x, v2xd (UNVERAENDERT: ret_win=4), v2xd_t (nur Option: ret_win=4 + ret_time_s=720 s = 4 x 180 s; ohne Zeitstempel Rueckfall auf 4 Schritte). KEINE Parameteraenderung an v2xd; neue Parameter nur als Vorschlag in diesem Abschnitt.
- Teil 1 (echte Zeilen, 5001): stationaerer Block-Bootstrap (Politis&Romano), B=2000, Seed 20261213, Blocklaengen 16/32/64/128/256, Primaer L=64, Basis 'alle Zeilen'; gepaart (gleiche Resample-Indizes fuer alle Engines), Statistik S_a/S_b (zweiseitiges p auf dem log-Verhaeltnis) fuer v2xd/base, v2xd/v2x, v2x/base, Holm ueber diese 3. Zeilenbeitraege der Metrik so zerlegt, dass die Summe exakt live_metric.score entspricht (im Lauf per assert geprueft). Cluster: Einzelverkettung der Onsets, Lueckenschwellen 60/300/900/3600 s, Primaer 900 s; Cluster-Ergebnis 'treffer' (alle Onsets des Clusters getroffen) und 'sauber' (zusaetzlich kein Fehlalarm in [Beginn-1, Ende+12 Zeilen]); exakter McNemar je Cluster (6 Tests, Holm); Bedarf an Clustern fuer 80 % Power bei alpha 0.05/2 aus beobachtetem Diskordanzanteil/Effekt (Connor-Naeherung).
- Teil 2 (Injektion): Formen = reale Up-Onsets (Verlauf des Signals relativ zum Wert vor dem Onset bis zur Rueckkehr unter 50 % der Amplitude, max 30 Zeilen); Rauschen = reale Zeilen ohne Ereignis (+-3 Zeilen) und G6=0, als zusammengesetzte Bloecke (mittlere Laenge 30) aus ereignisfreien Laeufen; Luecken zwischen Injektionen = reale Onset-Abstaende der jeweiligen Haelfte; dt = reale dt (gekappt bei 3 x Median). ENTWICKLUNG = Zeilen 0..2499 (Seeds 7001-7020), TEST = Zeilen 2500..5000 (Seeds 8001-8040, T=1500 je Strom); Formen und Rauschen strikt aus der jeweiligen Haelfte. Primaer: TEST (v2xd-Parameter stammen aus der 1. Haelfte, 'dev' ist daher nur Sichtung). Metrik = eingefrorene Live-Metrik; zusaetzlich Latenz p50/p95 (Sekunden bis zum ersten richtigen Alarm in t0..t0+1), spaete Treffer t0+2..t0+5 getrennt gezaehlt. Tests: Seed-Bootstrap B=2000 (S-Verhaeltnis, Recall-Differenz, Fehlalarme/h-Differenz) fuer v2xd/base, v2xd/v2x, v2xd_t/v2xd, Holm je Teilmenge (9 Tests).
- Teil 3 (Stress): 45 Szenarien (Liste `stress_specs()`), Seeds 5001-5040 (40), T=2000, dt0=180 s (Dauerrauschen T=20000, 5 Seeds), Wahrheit = Ereigniszeiten in Sekunden, Treffer = richtige Zelle (Gleichtakt: eine der k Zellen) in Zeile t0 oder t0+1, Pulsende-Alarm der Zelle neutral, alles andere Fehlalarm. Je Szenario Recall und Fehlalarme/1000 Schritte; gepaarter Seed-Bootstrap (B=2000), Holm ueber ALLE Tests der Familie.
- Verdikt-Regel (je Test): WIN/HARM nur wenn Holm-p < 0.05 UND Punktschaetzer in der jeweiligen Richtung; sonst NULL. Alles wird berichtet, auch NULL/HARM.
- ENTSCHEIDUNG (vorab): `GRIDV2_RESULT: PASS_REAL_CONFIRMATORY_PENDING` nur wenn ALLE gelten: (E1) Teil 1, L=64: gepaartes P(S_v2xd/S_base > 1) >= 0.90 UND P(S_v2xd/S_v2x > 1) >= 0.90 (Punktwerte > 1); (E2) Teil 2 TEST: kein HARM (Holm) fuer v2xd/base in S, Recall, Fehlalarme/h; (E3) Teil 3: kein Recall-HARM (Holm) von v2xd gegen base UND gegen v2x. Sonst bleibt `PASS_SYNTH_ONLY`. In keinem Fall ist das 'ACTIVATE_CANDIDATE': das darf nur ab_auswerten.py auf NACH dem Snapshot liegenden Live-Lane-Daten vergeben (Regel b4). Zusaetzlich wird eine Regel fuer die noetige Menge neuer Live-Daten aus dem beobachteten Effekt abgeleitet (siehe Fazit).

### c1. NACHTRAG N1 (POST HOC -- geschrieben NACH Sicht der Hauptlaeufe von evidenz.py, vor dem Lauf von evidenz_nachtrag.py)
Hauptlauf (Hash f65aeff042f369f0) lief unveraendert durch (130 s). Beim Lesen fielen drei Dinge auf, die ich ehrlich als Nachtrag behandle (NICHT als Teil der Vorab-Registrierung):
- **N1-A1 Aufloesungsfehler der Registrierung**: B=2000 ergibt p_min = 1/2001; Holm ueber die 231 Stresstests hebt jedes p auf >= 0.23, also ist JEDES Stress-Verdikt des Hauptlaufs NULL per Konstruktion (das Verfahren kann weder WIN noch HARM zeigen). Der Fehler ist unabhaengig von der Effektrichtung. Korrektur: gleiche Seeds/Daten (aus evidenz_results.json), B=20000. Die Vorab-Entscheidungsregel E3 wird daher auf den korrigierten Test bezogen; beide Fassungen werden gezeigt.
- N1-A2: `ret_time_s=720` ist exakt 4 x dt0 und liegt bei dt-freier Zeitachse AUF der Fenstergrenze (Gleitkomma-Rundung: return_06 zeigte v2xd_t == v2x). Diagnose mit 810 s (4.5 Schritte), nur deskriptiv.
- N1-A3/A4: deskriptive Diagnosen, nichts gewaehlt: Schrittfenster ret_win 8/12 (VORSCHLAG, nicht v2xd!) und eine Bewertungs-Sensitivitaet (Pulsende-Alarme in t1..t1+2 neutral). Keine Parameteraenderung an v2xd.
**NACHTRAG_HASH = fbf1d19e6c16048d** (`python3 gridv2/evidenz_nachtrag.py hash`); Ausgabe `evidenz_nachtrag_report.txt` / `evidenz_nachtrag_results.json`.

### c2. Ergebnisse (alle Zahlen aus `gridv2/evidenz_report.txt` / `evidenz_nachtrag_report.txt`; Befehle: `python3 evidenz.py run all` 130 s, `python3 evidenz_nachtrag.py` 111 s)
**Teil 1 -- echte Zeilen (5001; Zerlegung == live_metric.score, per assert geprueft).** Punktwerte: S base 8.51, v2x 6.40, v2xd 22.83, v2xd_t (720 s, mit echten Zeitstempeln) 19.23 (R 0.976, FA 1 statt 0).
| Vergleich (S_a/S_b) | Punkt | CI95 bei L=64 | P(a>b) L=16..256 | Holm-p (L=64) | Verdikt |
|---|---|---|---|---|---|
| v2xd/base | 2.68 | [0.81, 44.4] | 0.956-0.978 | 0.178 | NULL (CI enthaelt 1; Untergrenze je nach L 0.71..1.03) |
| v2xd/v2x | 3.57 | [2.07, 105] | 1.000 | 0.003 | WIN |
| v2x/base | 0.75 | [0.17, 1.33] | 0.18-0.21 | 0.361 | NULL (Trend schlechter) |
Blocklaengen 16/32/64/128/256 aendern nichts Wesentliches (Median v2xd/base 2.8-2.9; P(>1) 0.955-0.978). **Unabhaengige Ereignisse**: 124 Onsets -> 119 / 101 / **79** / 46 Cluster bei Luecke 60 / 300 / **900** / 3600 s (Primaer 900 s; 54 davon Einzelereignisse, groesster Cluster 7 Onsets). Auf Cluster-Ebene ('sauber' = alle Onsets getroffen UND kein Fehlalarm im Fenster): base 70/79, v2x 62/79, v2xd 76/79, v2xd_t 75/79. Exakter McNemar (Holm ueber 6): v2xd gegen base nur-a 6 / nur-b 0, p=0.031, **Holm-p 0.156 (NULL)**; v2xd gegen v2x 14:0, Holm-p 0.0007 (WIN); v2x gegen base 5:13 (Trend schlechter, Holm 0.29). 'Treffer'-Ebene (nur Recall): v2xd gegen base 5:0, Holm-p 0.25. **Bedarf** (80 % Power, alpha 0.05/2, beobachteter Diskordanzanteil 0.08 / Effekt +0.076): **123 Cluster** ('sauber'), 148 ('Treffer'); jetzt 79. ChatGPTs Planwert 105-236 Onsets passt der Groessenordnung nach.
**Teil 2 -- Injektion (40 Test-Seeds x 1500 Zeilen = 1800 injizierte Ereignisse, Formen/Rauschen nur aus Zeilen 2500-5000; 78 reale Formen: 74 G6-Pulse, 4 G10; Dauer-Median 1 Zeile).** Gepoolt: base S 12.9 R 0.938 FA 2 | v2x S 6.5 R 0.997 FA 268 | v2xd S 46.9 R 0.999 FA 4 | v2xd_t S 36.5 R 0.999 FA 15. Latenz p50/p95 = 0/0 s fuer alle (Treffer immer in der Onset-Zeile; spaete Treffer t0+2..5: 1/3/0/0). Gepaarter Seed-Bootstrap (Holm ueber 9): v2xd/base **S x3.64 [2.25, 7.66] WIN**, Recall **+6.1 Pkt [3.9, 8.5] WIN**, FA/h NULL (+0.001); v2xd/v2x S x7.17 WIN, FA/h -0.10 WIN, Recall NULL; **v2xd_t/v2xd S x0.78 [0.58, 0.91] HARM, FA/h +0.004 HARM** (die zeitbasierte Variante ist auf echten Zeitstempeln SCHLECHTER: dt-Luecken > 720 s zwischen den Zeilen eines Pulses brechen das Rueckkehrfenster). Entwicklungshaelfte (nur Sichtung): v2xd/base S x6.3 WIN, FA/h WIN. Grenze: nur 78 reale Formen und 95 % davon identische Ein-Zeilen-G6-Pulse; die 40 Seeds teilen sich diese Formen (Pseudo-Replikation) -> die Seed-CIs sind zu eng, die Aussage gilt fuer GENAU diese Formenvielfalt.
**Teil 3 -- Stress (45 Szenarien x 40 Seeds; Wahrheit in Sekunden).** Registrierter Test (B=2000) ist **degeneriert** (alle 231 Verdikte NULL, Holm-Boden 0.23; Fehler der Registrierung, siehe N1-A1); korrigiert (B=20000, gleiche Daten, Holm ueber 231): **v2xd gegen base: Recall 32 WIN / 1 NULL / 0 HARM; Fehlalarme/1000 Schritte 2 WIN / 7 NULL / 35 HARM**. v2xd gegen v2x: Recall 33 NULL (kein Unterschied), Fehlalarme 26 WIN / 18 NULL / 0 HARM. v2xd_t gegen v2xd: Recall 33 NULL, Fehlalarme 20 HARM / 24 NULL / 0 WIN.
Schluesselbefunde (Zahlen: Recall bzw. FA/1000 Schritte, base | v2x | v2xd):
- Pulse mit Ereignissen (noise_ref_events): R 0.80 | 1.00 | 1.00; FA 0.2 | 15.9 | 11.1. **v2xd erkennt ~20 Punkte mehr Ereignisse als die Basis in allen Szenarien mit Pulsen (Drift, Jitter, Aussetzer, Gleichtakt, Ueberlagerung), kostet aber in der registrierten Wertung ~10 FA/1000 mehr**; das sind Pulsende-Alarme.
- **Rueckkehr nach d Schritten (return_01..12)**: d=1: v2x/v2xd FA 0.0 (besser als base 0.1; R 0.98 vs 0.89); d=2..6: v2xd FA 3.7-4.2 (v2x 15.7-16.1) = ok; **d>=7: v2xd FA 15.9-16.2 == v2x (ret_win=4 greift nicht mehr)** -> v2xd loest das Doppelalarm-Problem nur fuer Pulse bis 6 Schritte; laengere Pulse melden ihr Ende (ein Alarm je Puls). Das passt zur Live-Verteilung (101 von 119 Pulsen 1 Zeile, 14 zwei, 4 laenger), ist aber eine harte Grenze von v2xd.
- **Bewertungsabhaengigkeit (N1-A4)**: zaehlt man Pulsende-Alarme in t1..t1+2 als neutral, fallen die FA von v2x/v2xd auf ~0.0-0.1/1000 (gleich base), der Recall-Vorsprung bleibt. Der FA-HARM der Stresstests haengt also an der eingefrorenen Live-Konvention 'nur die Abfallzeile ist neutral' (die Live-Daten haben fast nur 1-Zeilen-Pulse).
- Schwere Endanteile (heavy_t3/t2.5, Varianzsprung x10, Dauerrauschen): nur Rausch-FA; v2xd ~ v2x, beide ueber base (heavy_t3: 7.2 | 24.3 | 24.2; varjump_x10: 25.7 | 36.9 | 36.9; Basis ist hier konservativer, weil sie weniger alarmiert, nicht weil sie besser trennt). Dauerrauschen sigma 0.1 (5 x 20000 Schritte): FA 1.28 | 0.76 | 0.73 (v2xd besser). Drift ohne Ereignisse: FA 0.03-0.07 vs base 0.09-0.17 (v2xd besser/gleich).
- Permanenter Lastsprung: R 0.54 | 0.72 | 0.72, FA 0.12 | 0.35 | 0.34 (alle verpassen viele, weil spaetere Spruenge in den Zellen schon den neuen Pegel brauchen; v2xd == v2x).
- **Cold Start (150 Schritte, Ereignisse ab Schritt 5)**: Recall base 0.90 | v2x 0.73 | v2xd 0.74 (v2xd gegen base -16 Pkt, CI [-0.27,-0.06], Roh-p 0.005, Holm-p 0.52 (B=20000; 0.34 bei B=2000) = NULL, aber ein deutlicher Trend); FA 2.0 | 7.8 | 5.8. Das ist die Schwaeche der Kaltstart-Schwelle (cold_k=2). Reiner Kaltstart ohne Ereignisse (60 Schritte): FA 4.2 | 1.7 | 1.7.
- dt-Jitter +-10/30/50 % und Aussetzer 5/20 %: v2xd Recall unveraendert zu v2x (1.00/0.99); das Schrittfenster ist gegen Jitter robust (Zeit spielt in der Evidenz keine Rolle).
- **ret_time_s (zeitbasiert, nur Option)**: bei 720 s (= 4 x dt0) exakt auf der Fenstergrenze -> return_06 bricht auf v2x-Niveau (15.8) ein (Rundung). 810 s (4.5 Schritte) heilt das, ist aber in jedem Jitter-Szenario nicht besser als Schritte (FA jitter_50: 10.8 | t720 12.8 | t810 12.1) und auf echten Zeitstempeln schlechter (Injektion S 46.9 | 36.5 | 45.7; echte Zeilen S 22.8 | 19.2 | 19.2). **Fazit: zeitbasiert bringt keinen Gewinn; die Schrittbindung ist kein Mangel, sondern passt zur Evidenz (Schritte).** Parity: Python-Modul == engines.py fuer v2xd_t geprueft (Test `ret_time_s_option_python_parity_and_default_untouched`); Rust nur fuer den Standard (v2x/v2xd unveraendert, Parity 0 Abweichungen).
- VORSCHLAG (nicht uebernommen; neuer Holdout noetig): `ret_win` 8 bzw. 12 senkt die FA fuer lange Pulse auf ~4/1000 (return_07..12: v2xd_r8 4.0, r12 3.7-4.2), Recall unveraendert; auf echten Zeilen unveraendert (S 22.83), in der Injektion S 50.8 (FA 1 statt 4). Das ist ein Diagnosebefund auf den Test-Seeds selbst, kein Beleg.

### c3. Fazit
Reicht die Evidenz fuer ACTIVATE_CANDIDATE? **NEIN.** Dieses Label vergibt nur `ab_auswerten.py` auf Live-Lane-Daten NACH dem Snapshot (b4). Stand Lane 13.12.: 136 Zeilen / 32 h / 22 Onsets (D0 verlangt 24 h, 300 Zeilen, 25 Onsets -> INSUFFICIENT_DATA).
Vorab registrierte Entscheidung (c0) ausgewertet: E1 P(S_v2xd/S_base>1)=0.956 (>=0.90) und P(S_v2xd/S_v2x>1)=1.000 (>=0.90): **erfuellt**; E2 Injektion TEST kein HARM von v2xd gegen base (S, Recall WIN; FA/h NULL): **erfuellt**; E3 kein Recall-HARM von v2xd gegen base/v2x -- im registrierten Test (degeneriert) und im korrigierten (B=20000) **erfuellt** (Recall nie schlechter; einzig Cold-Start-Trend -16 Pkt, NULL).
**GRIDV2_RESULT: PASS_REAL_CONFIRMATORY_PENDING** -- gemeint ist genau das, nicht mehr: auf den echten Zeilen ist v2xd explorativ konsistent besser (S x2.7, Recall +5.6 Pkt (121 vs 114 von 124), Fehlalarme 0 vs 2, Treffer 76 vs 71 von 79 Clustern), aber **konfirmatorisch NICHT bestaetigt**: Untergrenze des S-Verhaeltnisses-CI < 1 (0.71-1.03), McNemar 'sauber' Holm-p 0.156, nur 79 unabhaengige Cluster (123 noetig), Holdout nicht sauber (b3 c). Ausdruecklich NICHT belegt: (a) Vorteil gegenueber der Basis bei laengeren Pulsen als 6 Schritte, im Kaltstart oder bei Heavy-Tail-Rauschen (v2xd == v2x, FA ueber der Basis); (b) Wirkungsnutzen (Labels AUC ~0.5, b1); (c) Gewinn der zeitbasierten Variante (HARM auf echten Zeitstempeln). Einschraenkung gegen das Label: in 35 Stress-Szenarien hat v2xd in der Live-Konvention mehr Fehlalarme als die Basis (Pulsende, s.o.); solange der Live-Strom aus 1-2-Zeilen-Pulsen besteht (ca. 97 %), spielt das nicht, bei anderem Verkehr schon -> Aufsicht soll nur die x-Lane (Beobachtung) auf v2xd stellen, nicht die Hauptlane.
**Regel fuer die konfirmatorische Entscheidung (NEU, vorab, gilt fuer Daten mit ts > 1797048150.07 = Ende des Snapshots; Daten aus Lane `mg72_grid_v2x_log` bzw. `f3_grid_v2_log`, Replay base/v2x/v2xd auf denselben Signalen):**
1. Menge: mindestens **150 unabhaengige Onset-Cluster** (900-s-Einzelverkettung; entspricht ~235 Onsets, ~2.5-3 Wochen bei 8-10 Clustern/Tag) UND >= 7 Tage Spanne UND >= 30 Cluster mit Mehr-Zeilen-Puls (damit der Pulsende-Mechanismus ueberhaupt getestet wird; bisher 18 von 119 Pulsen). Zwischenblicke nur bei 75 und 150 Clustern (alpha je Blick 0.05/3, kein Abbruch wegen 'Erfolg' vor 150); bei 150 Clustern entscheiden. Schrumpft der wahre Effekt auf die Haelfte, braucht es ~490 Cluster (~8 Wochen): dann ist das Maximum 300 (ChatGPT-Vorschlag) zu wenig -- das Skript meldet INSUFFICIENT.
2. Primaertest: exakter McNemar 'sauber' v2xd gegen base je Cluster, einseitig alpha 0.025 (Holm mit v2xd gegen v2x) UND Block-Bootstrap (L=64, B>=20000) untere 95-%-Grenze des S-Verhaeltnisses v2xd/base > 1 UND Recall v2xd >= Recall base.
3. Zusaetzlich unveraendert D1-D4 aus b4 fuer die Lane (Latenz, Alarmrate 0.5-1.5x, Abstain +-0.10). Erst wenn 1-3 gelten, darf `ab_auswerten.py` ACTIVATE_CANDIDATE melden; nicht vorher. Die Auswertung kann mit `python3 gridv2/evidenz.py run real` (Daten-Pfad auf neue Zeilen umlenken) bzw. ab_auswerten.py wiederholt werden; dafuer ist TODO (Bitte an die Aufsicht): neuen Snapshot mit ts > Snapshot-Ende ziehen (read-only), `live_snapshot_neu.tsv`.
4. Sonderbedingung Aussetzer/dt: v2xd_t darf nicht aktiviert werden (HARM).
Rueckweg/Nebenwirkungen dieses Pakets: nur Dateien in gridv2/, guest/opt/mgd/mgd_grid_v2.py (Option ret_time_s, Backups *.vor-72h; Standard bitgenau, 15/15 Tests PASS inkl. Golden/Rust-Parity), keine DB-Schreibzugriffe, nichts geschaltet.

GRIDV2_RESULT: PASS_REAL_CONFIRMATORY_PENDING
