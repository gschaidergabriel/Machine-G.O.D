# Eingefrorene Metriken thal2 (Thalamus-Tor Neukalibrierung, festgelegt VOR dem ersten Variantenlauf; sha256 steht im Bericht)
Datenbasis (Replay `thal2_replay.py`): die 355 ECHTEN Router-Signale von /var/tmp/amythal-data/signals.jsonl (5,3 h, mit echter sev/Key/Text) als Kern, dazu die VOR dem Router verlorenen Wiederholungen, die der Live-Zaehler zeigt (epq.mood je 60 s mit letztem Wert, immune.unit_down 4 Dienste je ~15 min, omni.backend up je 15 min) und einige markierte synthetische Zwischenfaelle (Dienst orange/rot und wieder gruen, Backend down/up). Synthetisches ist im Bericht als solches ausgewiesen. Split nach Zeit: erste Haelfte = Abstimmung (A), zweite = Holdout (B). Zustand laeuft durchgehend (kein Reset).
Klassen je Signal: MUSS = (geschuetzter Kind sev>=.5 [immune.unit_down, kanal.ausfall, amygdala.alarm] ODER irgendein sev>=.8 ODER Regel R aus METRIKEN.md ODER Zustandswechsel [Text einer Zustands-Quelle (unit_down, kanal.ausfall, omni.backend, kanal.zustand, connector.changed) weicht von der vorigen derselben Quelle ab, inkl. Erholung "wieder verbunden"/gruen]). GEAENDERT = anderer Text als der vorige derselben Quelle (und nicht MUSS). WIEDERHOLUNG = identischer Text wie der vorige derselben Quelle.
M1 Verlust MUSS = Anteil verworfener MUSS-Signale. Ziel exakt 0 (hart).
M2 Alarm-Recall = 1 - Verlust der Regel-R/sev>=.6-Alarme. Ziel 1.0.
M3 Verlust GEAENDERT <= 1 %.
M4 Frische: je Quelle mit TTL aus mgd_gwt_router.KINDS: Anzahl Luecken zwischen zwei durchgelassenen Signalen > TTL (nur wenn die Quelle weiter sendet). Ziel 0.
M5 Entlastung = Anteil verworfener WIEDERHOLUNGEN (hoeher besser, Nebenbedingung M1-M4 erfuellt) und Quote would_drop/seen (berichtet, Band 5-60 % des Altkriteriums).
M6 Latenz decide() p50/p99 in us (Ziel p99 < 100 us Python).
M7 Parity: Gating (Python) == Rust (amythal) auf dem Replay: gleiche Gains (1e-9) mit Profil aus und an; Original-Gating-Tests unveraendert gruen.
Auswahl: nur Konfigurationen mit M1=0, M2=1.0, M3<=1 %, M4=0 auf Teil A; unter ihnen groesste Entlastung; berichtet wird Teil B (Holdout). Keine Aenderung der Gating-Konstanten (RELAY_SCHWELLE, Basisgains, Gewichte): sie sind der Rust-Parity-Vertrag.

## Nachtrag (ehrlich, NACH den ersten Laeufen; die sha256 oben gilt fuer die Fassung davor)
- M4 (Frische) gestrichen: der Router verwirft identische Wiederholungen selbst (`mgd_gwt_router.post`: Hash gleich -> `unchanged`, unabhaengig von TTL). Ein Heartbeat des Tors fuer identische Wiederholungen verschiebt nur, WER verwirft, und senkt die Quote kuenstlich: nicht uebernommen. `heartbeat_s` bleibt als abschaltbare Faehigkeit im Lader (Standard leer), steht nicht im Profil.
- Zusaetzliches Szenario `--dense`: Zustandsquellen (4 Dienste, 3 Konnektoren, Backend) im 60-s-Takt statt 15 min (der Live-Zaehler zeigt Bursts je Hook-Aufruf, Quote 72 %; das dichte Szenario bildet die Quote nach: ~80 %). `--calm`: Stimmung bewegt sich ~7/h wie im Live-Zaehler (jede 5. echte Stimmungsaenderung des 11.12.).
- Auswahl danach: M1=0, M2=1.0, M3<=1 % auf A; groesste Entlastung unter diesen; Bericht B.
