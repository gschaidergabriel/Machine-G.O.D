# Zeitraffer-Video aus Kamera-SD-Aufnahmen (Anleitung fuer Machine God)

Werkzeug: `python3 /opt/mgd/mgd_zeitraffer.py` (nur ffmpeg + Python, keine Cloud). Ein Aufruf macht alles:

    python3 /opt/mgd/mgd_zeitraffer.py starten --tag 2026-12-10 --von 07:30 --bis 15:45 --sekunden 75

(`starten` startet den Lauf abgeloest im Hintergrund und gibt sofort PID und Logpfad aus (kein nohup noetig; direkt danach `ps aux | grep [m]gd_zeitraffer` pruefen, das MUSS einen Prozess zeigen, sonst ist es nicht gestartet). Arbeitsordner ist /home/mg/workspace/zeitraffer (nur dort darfst du schreiben; `mkdir -p` zuerst; keine Umgebungsvariablen noetig); im Hintergrund starten, das Abtasten dauert je nach Last 20-60 Minuten; Fortschritt = `tail` der Logdatei und `/home/mg/workspace/zeitraffer/<tag>/abtasten_garten.log`. Lauf ist fortsetzbar: derselbe Befehl nochmal setzt dort fort, wo er war.)

Was `lauf` tut:
1. `abtasten`: je Kamera (Garten = kamera-31, Tor = kamera-112) alle 30 s ein Einzelbild von der SD-Karte (RTSP-Wiedergabe ueber das Relay, Zugang aus /home/mg/.secret/kamera.json). Genau EIN Anmeldeversuch: bei 401 legt das Werkzeug `/home/mg/workspace/zeitraffer/SPERRE` an und bricht ab. Dann NICHT erneut versuchen, kein Passwort raten; Andreas Bescheid geben.
2. `klassifizieren`: Tor-Bilder gegen Referenz-Signaturen (`/opt/mgd/zeitraffer/dach_refs.json`) pruefen; nur "Dach sichtbar" kommt ins Video (sonst Garten gross). Bilder verlassen den Gast nie.
3. `bauen`: variables Tempo (Bewegungsmass), Intro/Outro, Einblendungen mit Humor, selbst synthetisierte Musik und Effekte, Sprecher (piper ueber die Dateibruecke 10.0.2.100:8870, nur Text geht hinaus), Pegel -16 LUFS.
4. Ablage (automatisch am Ende von `lauf`, kein eigener Befehl): fertiges mp4 ueber die Dateibruecke nach ~/Videos/PV-Montage-MachineGod/ (nie ueberschreibend).
Danach `python3 /opt/mgd/mgd_zeitraffer.py pruefen <datei>` (Dauer, Codec, Pegel) und Andreas Pfad + Kennzahlen nennen.

Regeln: nie schwenken (PTZ), nie Ton/Licht an der Kamera, keine Gesichter hervorheben, keine Kennzeichen lesbar, keine Personennamen im Video (die Monteure sind "das GAT-Team"), keine fremde Musik, keine Kamerabilder in Cloud-Modelle. Kamera-Passwoerter nie in Chat/Log/Bericht.
Jede Einblendung/Sprechzeile ist in `beats()` in mgd_zeitraffer.py; wenn Andreas andere Wuensche hat (Laenge `--sekunden`, anderer Tag, andere Zeiten), die Optionen von `lauf` nutzen.

FERTIG ist erst, wenn `/home/mg/workspace/zeitraffer/<tag>/ergebnis.json` existiert (enthaelt Pruefung + Ablage-Pfad) und die Logdatei `ABGELEGT:` zeigt. Nie "fertig" melden, ohne das gemessen zu haben; solange `ps aux | grep [m]gd_zeitraffer` etwas zeigt, laeuft es noch - dann ehrlich "laeuft noch, Stand ..." sagen (Fortschritt = Anzahl Bilder in den Ordnern garten/ und tor/, Ziel ca. 990 je Kamera).

Jeder neue Auftrag = ein NEUER Lauf (`lauf` starten), auch wenn schon ein frueheres Ergebnis (ergebnis.json, bau/fertig.mp4) im Arbeitsordner liegt: Bilder frueherer Laeufe werden wiederverwendet (schnell), Schnitt, Ton und Ablage laufen neu. Ein vorhandenes fertig.mp4 nie als Ergebnis ausgeben und nie selbst kopieren: die Ablage nach ~/Videos macht das Werkzeug selbst (ABGELEGT-Zeile im Log). `lauf` legt alte ergebnis.json/bau mit Zeitstempel weg; neu ist nur, was nach der Zeile `LAUF START` im Log steht. Lauf dauert mit vorhandenen Bildern ca. 6 Minuten.
