# FORSCHUNG (mgd-72h, Paket E/5) - Stand 2026-12-12

Methode: arXiv-API (export.arxiv.org, https), Crossref-API, GitHub-API, jeder Link per `curl -L` geprueft (Status + Titel der Seite bzw. Crossref-Titel). Kein Free-Pool als Quelle. ChatGPT-Chrome war nicht verbunden. Abstract-Befunde sind aus den arXiv-Abstracts, nicht aus Volltexten; Zahlen nur, wenn im Abstract genannt.
Status-Legende: 200 = Seite lieferte HTTP 200 mit passendem Titel. "DOI 302/Crossref" = doi.org antwortet 302, der Verlag blockiert Bots (403/Cloudflare), Titel per Crossref bestaetigt. "DOI 200" = Verlagsseite per Redirect erreichbar, Titel per Crossref bestaetigt.
Ehrlich: Nicht gefunden wurden belastbare Papers zu Leptos-Stabilitaet und zu Soak-Test-Methoden fuer Rust-UIs; Thema 4 stuetzt sich auf Software-Aging-Literatur (allgemein) plus Projekt-Repos. Kandidaten H20-H35 stehen in loop/hypothesen-forschung.json (alle `kandidat`, ungetestet).

## 1. Bio-inspirierte Selbstverbesserung (Konsolidierung, SHY, Metaplastizitaet, Neuromodulation, Allostase, Predictive Coding, Active Inference)
| # | Quelle | Status | Befund (2 Saetze) | Relevanz MGD |
|---|---|---|---|---|
| 1.1 | McClelland, McNaughton, O'Reilly 1995, "Why there are complementary learning systems..." https://doi.org/10.1037/0033-295x.102.3.419 | DOI 302/Crossref | Schnelles Hippocampus-System plus langsames Neokortex-System, Verzahnung durch Replay vermeidet Ueberschreiben. | Grundlage fuer EEA-Replay und gwt-Replay (H20, H21, H22). |
| 1.2 | Arani et al. 2022, CLS-ER https://arxiv.org/abs/2201.12604 | 200 | Zwei semantische Langzeit-/Kurzzeit-Speicher (gleitende Mittel) wechselwirken mit Experience Replay. | Kandidat H20 (langsamer EMA-Speicher im GWT). |
| 1.3 | SYNERgy (Synaptic consolidation + Replay) https://arxiv.org/abs/2206.04016 | 200 | Kombiniert Schutz wichtiger Synapsen mit dualem Replay-Speicher fuer allgemeines kontinuierliches Lernen. | Kandidat H24 (Schutz haeufig genutzter Spuren). |
| 1.4 | Tononi & Cirelli 2014, Sleep and the Price of Plasticity (SHY) https://doi.org/10.1016/j.neuron.2013.12.025 | DOI 200 | Wachheit steigert synaptische Staerke netto, Schlaf skaliert global herunter, spart Energie und Platz. | H07 schon im Loop; Variante H23 (sanfter, haeufiger). |
| 1.5 | Biologically inspired sleep algorithm for ANNs (2019) https://arxiv.org/abs/1908.02240 | 200 | Nach dem Training laeuft eine Offline-Phase mit STDP, die Gewichte verfeinert. | Stuetzt "Schlafphase" im Zyklus statt Dauer-Replay. |
| 1.6 | Not Just After One: sleep-inspired replay (2026) https://arxiv.org/abs/2606.08447 | 200 | Mehrere Aufgaben nacheinander lernen, dann EINE unsupervised Schlafphase stellt alle teilweise wieder her. | Kandidat H21 (Replay nur nach Block). |
| 1.7 | Slumbering to Precision, Sleep Replay Consolidation (2026) https://arxiv.org/abs/2603.07867 | 200 | Post-Training-Schlafphase mit Replay interner Repraesentationen verbessert Kalibrierung, ergaenzt Temperature Scaling. | Kandidat H22 (Konfidenz-Kalibrierung EEA). |
| 1.8 | Abraham & Bear 1996, Metaplasticity https://doi.org/10.1016/s0166-2236(96)80018-x | DOI 200 | Die Plastizitaet selbst haengt von der Aktivitaetsgeschichte ab (Schwelle verschiebt sich). | Grundlage H24. |
| 1.9 | Neuromimetic metaplasticity for continual learning (2024) https://arxiv.org/abs/2407.07133 | 200 | Mischung stabiler und flexibler Synapsen ermoeglicht Lernen ohne katastrophales Vergessen. | Kandidat H24. |
| 1.10 | Doya 2002, Metalearning and neuromodulation https://doi.org/10.1016/s0893-6080(02)00044-8 | DOI 200 | Neuromodulatoren steuern Meta-Parameter (Lernrate, Exploration, Zeithorizont). | Kandidat H25; Dopamin/Befinden-Schicht. |
| 1.11 | Backpropamine (2020) https://arxiv.org/abs/2002.10585 | 200 | Neuromodulierte Plastizitaet, selbst gesteuert und differenzierbar, verbessert Lernen in ANNs. | Kandidat H25. |
| 1.12 | Sterling 2012, Allostasis: a model of predictive regulation https://doi.org/10.1016/j.physbeh.2011.06.004 | DOI 200 | Regulierung ueber vorausschauende Sollwert-Anpassung statt starrer Homoestase. | Grundlage H26, H31. |
| 1.13 | Linking Homeostasis to RL (HRRL, 2025) https://arxiv.org/abs/2507.04998 | 200 | Belohnung = Reduktion der Abweichung innerer Zustaende; erzeugt Risikoaversion und vorausschauende Regulierung. | Kandidat H26 (EPQ/Allostase). |
| 1.14 | Seth 2016, Active interoceptive inference https://doi.org/10.1098/rstb.2016.0007 | DOI 302/Crossref | Emotion als aktive Inferenz ueber innere Koerperzustaende. | Rahmen fuer EPQ/Befinden als Interozeption. |
| 1.15 | Bastos et al. 2012, Canonical microcircuits for predictive coding https://doi.org/10.1016/j.neuron.2012.10.038 | DOI 200 | Abbildung von Vorhersage und Vorhersagefehler auf kortikale Schichten; Praezision gewichtet Fehler. | Kandidat H27. |
| 1.16 | On the relationship between PC and backpropagation (2021) https://arxiv.org/abs/2106.13082 | 200 | Predictive Coding nähert unter Bedingungen Backprop-Gradienten an. | Hintergrund; nicht direkt testbar im Bench. |
| 1.17 | Kumaran, Hassabis, McClelland 2016, What learning systems do agents need? https://doi.org/10.1016/j.tics.2016.05.004 | DOI 200 | Aktualisierte CLS-Theorie: Replay fuer Generalisierung, nicht nur Erinnerung. | Begruendung "gate" fuer Konsolidierung. |

## 2. Global-Workspace-Implementierungen und Bewertung
| # | Quelle | Status | Befund | Relevanz |
|---|---|---|---|---|
| 2.1 | Deep Learning and the Global Workspace Theory (2020) https://arxiv.org/abs/2012.10390 | 200 | Plaediert fuer explizite GWT-Implementierungen in Deep Learning (Modulintegration und Verteilung). | Rahmen fuer FAS-GWT. |
| 2.2 | Coordination Among Neural Modules Through a Shared Global Workspace (2021) https://arxiv.org/abs/2103.01197 | 200 | Ein begrenzter gemeinsamer Workspace mit Wettbewerb koordiniert Module statt paarweiser Attention. | Wettbewerb um begrenzten Platz = Baseline-Vergleich fuer gw_wettbewerb. |
| 2.3 | Multimodal Dreaming: GW world model RL (2025) https://arxiv.org/abs/2502.21142 | 200 | Traeumen im GW-Latentraum braucht weniger Umgebungsschritte und ist robust bei fehlender Modalitaet. | Zeigt "besser als Baseline" per Schritte/Robustheit; Vorbild fuer 4-Bedingungen-Vergleich. |
| 2.4 | "Theater of Mind" Global Workspace Agents (2026) https://arxiv.org/abs/2604.08206 | 200 | Ereignisgetriebener Broadcast-Hub mit entropiebasiertem Antrieb gegen Deadlocks. | Entropie-Antrieb als moeglicher Guard (Diversitaet). |
| 2.5 | Hypothesis on the Selection-Broadcast Cycle (2025) https://arxiv.org/abs/2505.13969 | 200 | Vorteil der zyklischen Selektion-Broadcast-Struktur in Echtzeitumgebungen. | Rechtfertigt Zyklusmetriken (Latenz je Zyklus). |
| 2.6 | The Ignition Index (2026) https://arxiv.org/abs/2608.05160 | 200 | Vier-Parameter-Sigmoid ueber Signalstaerke, Steilheit = Ignition; Shuffle-Kontrollen. | Messgroesse und Kandidat H32. |
| 2.7 | Does the Workspace Do the Work? (2026) https://arxiv.org/abs/2611.26018 | 200 | Transplantations-Test unterscheidet ignorieren/weiterreichen/neu kombinieren. | Messprotokoll H33 fuer FAS-GWT vs mgd_gwt. |
| 2.8 | Mashour, Roelfsema, Changeux, Dehaene 2020 https://doi.org/10.1016/j.neuron.2020.01.026 | DOI 200 | Aktueller Stand der GNW-Hypothese (Ignition, Broadcast). | Begriffsbasis. |
| 2.9 | Dehaene & Changeux 2011 https://doi.org/10.1016/j.neuron.2011.03.018 | DOI 200 | Experimentelle und theoretische Ansaetze zu bewusster Verarbeitung (nicht-lineare Ignition). | Begriffsbasis H32. |

## 3. Anomalie-/Alarm-Normalisierung (divisive Normalisierung, adaptive Schwellen, CUSUM, Habituation)
| # | Quelle | Status | Befund | Relevanz |
|---|---|---|---|---|
| 3.1 | Heeger 1992, Normalization of cell responses https://doi.org/10.1017/s0952523800009640 | 200 | Antwort eines Neurons wird durch gepoolte Aktivitaet der Nachbarn geteilt (Kontrastnormierung). | Kandidat H28 (Kanalnormierung im Thalamus). |
| 3.2 | Carandini & Heeger, Normalization as a canonical neural computation https://doi.org/10.1038/nrn3136 | 200 | Normalisierung als allgemeines Prinzip ueber Modalitaeten. | Kandidat H28. |
| 3.3 | Cortical Divisive Normalization from Wilson-Cowan (2019) https://arxiv.org/abs/1906.08246 | 200 | Divisive Normalisierung folgt als stationaerer Zustand der Wilson-Cowan-Dynamik. | Stuetzt Nachbarschafts-Kern fuer GRID-Zellkopplung. |
| 3.4 | Page 1954, Continuous Inspection Schemes https://doi.org/10.1093/biomet/41.1-2.100 | DOI 302/Crossref | Originalarbeit zu CUSUM. | Kandidat H29. |
| 3.5 | Blind Spot Paradox (2026) https://arxiv.org/abs/2610.05853 | 200 | Adaptive Modelle absorbieren 98.6 % des Fehlerschwalls, CUSUM/Page-Hinkley erreichen die Schwelle nicht. | Warnung: CUSUM auf Residuen adaptiver Organe kann blind werden (Guard in H29). |
| 3.6 | Bistable by Construction (2026) https://arxiv.org/abs/2606.19386 | 200 | Monitore mit Wanduhr-Halbwertszeit sind bei dt<=1 s Dauer-Alarm (20/20), bei dt>=60 s stumm; Ursache dt=0. | Hoechste Relevanz: gleiche Fehlerklasse fuer Befinden/Thalamus-Habituation (H30). |
| 3.7 | Adaptive Thresholding Heuristic for KPI anomalies (2023) https://arxiv.org/abs/2308.10504 | 200 | Schwelle aus Periodizitaet und beobachtetem Anomalieanteil, vermindert Fehlalarme. | Kandidat H31. |
| 3.8 | Sequential monitoring of concept drift with NNs (2026) https://arxiv.org/abs/2612.01521 | 200 | Sequentieller Test auf Drift mit Netz-Basislinie. | Hintergrund fuer GRID-Drift. |
| 3.9 | AlertGuardian (2026) https://arxiv.org/abs/2601.14912 | 200 | Alert-Lebenszyklus gegen Alarmmuedigkeit in Cloud-Systemen. | Vorbild fuer Amygdala-Alarmverdichtung. |
| 3.10 | Thompson & Spencer 1966, Habituation https://doi.org/10.1037/h0022681 | DOI 302/Crossref | Klassische neun Habituationsparameter (Spontanerholung, Reizspezifitaet). | Basis H01/H02; Rankin 2009 ist schon in H01. |

## 4. Rust-UI-Stabilitaet (Leptos/WASM, egui, Streaming, Soak, Wachhund)
| # | Quelle | Status | Befund | Relevanz |
|---|---|---|---|---|
| 4.1 | Not So Fast: WebAssembly vs native (2019) https://arxiv.org/abs/1901.09056 | 200 | Wasm im Mittel 45 % (Firefox) bis 55 % (Chrome) langsamer als nativ, Spitze 2.5x. | Native egui/iced als Gegenprobe zu WASM (H35). |
| 4.2 | Characterizing Software Aging in GPU LLM Serving (2026) https://arxiv.org/abs/2606.11916 | 200 | 216-h-Kampagne, statistisch signifikante Speicheralterung, Autokorrelation und Mehrfachtests beruecksichtigt. | Methodenvorlage fuer Soak (H34). |
| 4.3 | Software Aging in LLM-generated systems (2025) https://arxiv.org/abs/2510.24188 | 200 | Langlaufende generierte Dienste zeigen Alterung unter Dauerlast. | Warnung fuer Dienste mit generiertem Code. |
| 4.4 | Container-based services under software aging (2023) https://arxiv.org/abs/2308.12784 | 200 | Rejuvenations-Intervall muss gegen Ausfallkosten abgewogen werden. | Restart-Intervall des Wachhunds. |
| 4.5 | Rejuvenation for long-running real-time apps (2018) https://arxiv.org/abs/1811.08047 | 200 | Rejuvenation als QoS-Hebel bei Deadlines. | Wachhund-Politik. |
| 4.6 | egui (Repo) https://github.com/emilk/egui | 200 | Immediate-Mode-GUI fuer Web und nativ, aktiv (Push 2026-12-11, ca. 32.8k Sterne). | Kandidat Client (H35). |
| 4.7 | Leptos (Repo) https://github.com/leptos-rs/leptos | 200 | Signalbasiertes Web-Framework in Rust, aktiv (Push 2026-12-11, ca. 21.6k Sterne). | Kandidat Client. |
| 4.8 | axum (Repo) https://github.com/tokio-rs/axum | 200 | Server-Framework auf tokio, aktiv. | Serverteil (Websocket-pty-Bruecke). |
| 4.9 | systemd.service (WatchdogSec/Restart) https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html | 200 | Dienst muss per sd_notify "WATCHDOG=1" in WatchdogSec melden, sonst Neustart. | Wachhund-Muster (H34). |
| 4.10 | egui API https://docs.rs/egui/latest/egui/ | 200 | Dokumentation inkl. Repaint-Steuerung. | H35. |

## Kandidaten
Siehe loop/hypothesen-forschung.json (H20-H35, 16 Stueck, status `kandidat`). Mit "benoetigt Code" markierte brauchen eine neue Overlay-Logik in loop/mgd_loop_bench.py (Besitz anderer Agenten, hier nur Vorschlag). H34/H35 brauchen einen neuen Bench `ui_soak`.

## ChatGPT-Forschung (13.12. 15:35-15:50, Chat-Modus Plus, Browser 1/Profil 8, Chat https://chatgpt.com/c/6b1eacfd-ea68-83ec-b546-d2d9edb3f7fc; `chatgpt log research`) — Antworten sind VORSCHLÄGE, nicht lokal gemessen
### (a) GRIDv2: belastbare Evidenz bei wenig echten Daten
- Kernaussage ChatGPT: das Problem ist die Zahl unabhängiger informativer Ereignisse (hier 124 Onsets, evtl. weniger nach Korrektur der Abhängigkeit), nicht die Zeilenzahl; v2xd ist "explorativ überlegen, nicht konfirmatorisch validiert". Das deckt sich mit unserem INSUFFICIENT_DATA.
- Verfahren (Vorschlag): gepaarter Block-Bootstrap (stationary bootstrap, Politis&Romano 1994), gepaarter McNemar-Test je unabhängigem Onset (Bedarf grob 236 Onsets für +10 Punkte bei 30 % diskordanten Paaren, 105 für +15, 59 für +20; ChatGPT-Planwert, nicht gemessen), Surrogat-Zeitreihen (Theiler et al. 1992), semisynthetische Injektion realer Ereignisformen in reales Rauschen (20-50 Formen, getrennt in Entwicklung/Test), sequentieller Test mit Confidence Sequences (Howard et al., arXiv:1810.08240, vorab festgelegte Stopp-/Futility-Regel, Maximum z.B. 300 Ereigniscluster).
- Sweep mit 53 Varianten: Mehrfachtest-Korrektur (Holm 1979; Hansen SPA 2005), verschachtelte chronologische Validierung (Cawley&Talbot 2010), Parameter einfrieren vor dem konfirmatorischen Test; Hinweis: die 5001 Zeilen sind durch den Sweep schon "verbraucht" -> echter Holdout nur aus NEUEN Live-Daten.
- Pflicht-Stresstests: Drift, Lastsprung (permanent/transient), Gleichtakt (2/5/10 Zellen), dt-Jitter ±10/30/50 % + Dropouts, Rückkehr nach 1-12 Schritten (ret_win=4 ist an Schrittzahl, nicht an Zeit gebunden -> zeitbasierte Variante explorativ prüfen), Ereignisüberlagerung, Varianzsprünge/Heavy Tails, Dauerrauschen, Cold Start, Sättigung. Zusatzmetriken: Event-Level P/R/F1 (Tatbul et al. 2018, NeurIPS), Fehlalarme/h, Latenz p50/p95, Abstain-Risk-Coverage.
- Umsetzungsentscheidung (Aufsicht): GRIDv2 bleibt shadow; Auswertungspfad = ab_auswerten.py + Block-Bootstrap; zusätzlicher Stresstest dt-Jitter für ret_win in gridv2/ als offene Aufgabe.
### (b) Rust-UI-Leck (Leptos/WASM)
- ChatGPT-Priorisierung: P0 nicht freigegebene reaktive Owner/Effects, globale Listener/Closure::forget, mehrfach gestartete Polling-/Reconnect-Tasks; P1 instabile Keys, überlappende Resources; P2 unbegrenzte Puffer. Methodik: CDP HeapProfiler.collectGarbage + Memory.getDOMCounters alle 30 s, Heap-Snapshots Stunde 1/6/12/24, Isolationstests A-D (Polling ohne DOM / DOM ohne Netz / Reconnect / Mount-Unmount je 1000 Zyklen) vor dem nächsten 24-h-Soak; WASM-Linearspeicher wächst nie zurück (WebAssembly.Memory.buffer.byteLength zusätzlich messen); bekannte Leptos-Issues #834, #4065 (Fix in 0.8.3), #4082 (Listener-Abmeldung mit Capture) — Versionsbezug ungeprüft.
- LOKAL GEMESSEN (Agent rustui, 13.12.): die Ursache war KEIN Dispose-/Closure-Leck, sondern der Stream-Tab ohne DOM-Obergrenze (Karten 0->637, 12,99 Knoten + 6,7 Listener je Karte; Transkript konstant 23 Knoten). Fix: Fenster 200 + "frühere laden", Regressionstest LEAK (850->850 Knoten, 73->73 Listener nach GC), 30-min-Soaks PASS; neuer 24-h-Soak gestartet 13.12. 15:38. ChatGPT-Vermutung (Owner/Listener) trifft hier also nicht zu: gut als Checkliste, die Ursache kam aus der Messung.
### (c) Neue bio-inspirierte Loop-Hypothesen (6 Stück, ChatGPT-Entwürfe; Quellen laut ChatGPT, nur teilweise von uns geprüft)
1. Prioritized Replay (EEA): Auswahlwahrscheinlichkeit nach Fehler^0.6 gemischt mit 20 % Gleichverteilung, Budget konstant (Singer&Frank 2009; Schaul et al., arXiv:1511.05952). PASS: Holdout-Replay-Fehler >= 5 % besser; Wächter: Retention <= 1 Punkt schlechter.
2. CLS-Langsamkonsolidierung (EEA): slow += 0.02*(fast-slow) (McClelland, McNaughton, O'Reilly 1995). PASS: Forgetting nach Kontextwechsel >= 10 % geringer; Wächter: Neulernen <= 2 % schlechter. Voraussetzung: schneller+langsamer Speicherzustand.
3. BCM-Metaplastizität (EEA/GWT-Assoziationen): dw=eta*x*y*(y-theta), theta gleitet mit y^2 (Bienenstock/Cooper/Munro 1982; Abraham&Bear 1996). PASS: Assoziationsfehler >= 5 % besser; Wächter: Aktivierungsdiversität <= 5 % schlechter.
4. Noradrenerge Unsicherheit als Gain/Exploration (GWT, context_uncertainty; interozeptive Erweiterung nach Barrett&Simmons 2015, spekulativ). Wächter: Exploration <= +1 Punkt.
5. Dopaminerger signierter RPE für Bewertungslernen statt absoluter Salienz (Amygdala/EEA; Schultz, Dayan, Montague 1997).
6. Dishabituation: ereignisgetriggerte Wiederherstellung der Empfindlichkeit (Thalamus; Details siehe Chat).
- Übernahme: nach Prüfung der Quellen-Links ins Register (loop/hypothesen.json) als status 'offen' mit Adapter-Bedarf; in der laufenden Phase NICHT automatisch.
