# Eingefrorene Metriken der Kalibrierung (festgelegt VOR dem ersten Suchlauf; sha256 steht im Bericht)
Daten: data/gold_text.json (74 Alarm-Saetze Hand-Paraphrasen, 10 Waerme, 40 harmlose Beinahe-Treffer), data/gold_signals.json (74 Signale, 24 alert / 50 quiet), plus echte Router-Signale (Sammler, Regel R unten) und 400 echte Doku-Zeilen als Negative (docs/*.md, Seed 20261211).
Split: Seed 20261211, je Gruppe 50 % Train / 50 % Test. Gesucht wird NUR auf Train; berichtet wird Test.
M1 Text: positiv = Alarmsatz; vorhergesagt positiv = action in (warn, block) und Kategorie != warmth_bond. Precision, Recall, F1, Falschalarm-Rate (FPR) auf harmlos + Doku + Waerme.
M2 Signal: positiv = Label alert; vorhergesagt positiv = action in (warn, block) beim ersten Blick (frischer Zustand je Signal). Precision, Recall, F1, FPR.
M3 Echt-Signale (Regel R): alert iff (kind in kanal.ausfall/immune.unit_down/omni.backend UND sev >= .6 UND Text ohne "wieder verbunden|recovered|ok|clear") ODER Text enthaelt dringend|notfall|mahnung|frist|phishing|betrug|einbruch|rauch|feuer|wasserschaden|unauthorized|hacked|gestohlen|leak; sonst quiet. Nur Eingangs-Kinds (nicht amygdala.*, acc.*). Nur als Test, nie zum Trainieren.
M4 Gewoehnungsrate (Wiederholungen): bei Wiederholung desselben (kind, key, Text) nach dem ersten Mal: Anteil der Wiederholungen mit action >= warn (kleiner = besser, kritische Quellen duerfen nicht unter .85 Boden).
M5 Latenz: p50/p99 in Mikrosekunden fuer appraise_text (kurz) und appraise_signal.
Suche: Zufallssuche 3000 Proben (Seed 7) im Bereich _PROFILE_RANGE, Zielfunktion = F1(M1) + F1(M2) - 0.02 * Abstand zu den Vorwerten. Uebernahme nur wenn Test: F1 (M1+M2 Mittel) >= v1 + 0.02 UND FPR nicht schlechter UND M3-Precision nicht schlechter.

## Nachtrag (ehrlich, NACH dem ersten Suchlauf; die sha256 oben gelten fuer die Fassung davor)
- Der erste Lauf suchte Text- und Signal-Parameter gemeinsam; Ergebnis: die gemeinsame Annahme scheiterte an der Text-Seite (FPR .012 -> .017). Seither wird je Seite getrennt gesucht und angenommen (Text: cat_w + t_*, Signal: kind_w, Salienz-Koeffizienten, sig_t_*, Gewoehnung).
- Der erste, unbeschraenkte Signal-Kandidat senkte kanal.ausfall von ALARM auf WARN (Salienz .708 < sig_t_block .67..). Daraufhin wurden hinzugefuegt: M6 (Sicherheitsbedingung: jedes Gold-Signal, das v1 als `block` einstuft, bleibt `block`) und die Regel `sig_t_block` bleibt .75 (die Kalibrierung darf nur die WARN-Stufe bewegen; `--free-block` hebt das auf).
- M7 (Thalamus-Tor, gate_replay.py): Alert-Verlust muss 0 sein; Entlastung = Anteil verworfener Wiederholungen; Verlust an Wechseln <= 5 %. Die Varianten pro Kanal und pro Quelle wurden verglichen; die erste Fassung der Ausnahmen (nur sev >= .8) verlor 2 echte Alarme (kanal.ausfall sev .6/.7), danach: Veto-Kinds ab sev .5 und jedes Signal ab sev .8 nie gegatet.
- Zusaetzlich nur informativ (nichts daraus gewaehlt): Sensitivitaets-Sweep des v7-E-PQ-Filters.
