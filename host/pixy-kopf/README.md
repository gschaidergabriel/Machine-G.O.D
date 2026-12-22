# PIXY-Kopf (Machine God, Host-Seite) -- 15.12.2026

Die EMEET PIXY ist der schwenkbare Kopf von Machine God (Augen + Ohren). Alle anderen Kameras sind feste Aussenaugen (nie schwenken).
Machine God steuert, der Host liefert nur die Hardware-Schnittstelle. Weg aus der VM: `mgd-hostzugang` (nur waehrend einer Telegram-Runde des Besitzers, mit Lease) -> `pixy-kopf <befehl>`. Nichts ist nach aussen offen: Steuer-Socket `/run/user/1000/pixy-kopf/steuer.sock` (0600).

## Befehle (`pixy-kopf`)
| Befehl | Wirkung |
|---|---|
| `status` | Kopfstellung, wer ist im Bild (Name, Abstand cm, Kopfdrehung, spricht), Stimme, Zentrierung, Erkennungsrate |
| `schau links\|rechts\|oben\|unten\|mitte [--sekunden N]` | Kopf dreht (35 Grad / 22 Grad), haelt N s, dann folgt er wieder dem Gesicht |
| `schau winkel PAN TILT` | absolut in Grad (Pan +-140, Tilt -55..+80; Tilt unter -85 deckt die Firmware-Linse ab) |
| `schau zu <Person>` / `schau zu sprecher` | folgt dieser Person (sucht sie, falls nicht im Bild) bzw. dem Gesicht mit der meisten Mundbewegung |
| `folgen` / `stopp` / `ruhe` | Regler an / aus / Ruhestellung |
| `modus retina-fuehrt\|firmware-folgt\|privat` | wer fuehrt den Kopf (Standard retina-fuehrt); privat = Linse nach unten, Mikro aus |
| `rauschfilter an\|aus\|live`, `geste an\|aus`, `linse weit\|tele\|100..150` | Firmware-Schalter (siehe Bericht: Rauschfilter/Geste UNBELEGT, Linse = UVC-Zoom 1,0-1,5x) |
| `personen`, `benennen <Person> <Name> [--profil-id N]`, `profil-suche <Name>`, `zusammenfuehren <A> <B>` | Personen-Cluster und Profile |
| `einlernen [andreas] --sekunden N`, `einlern-stand`, `stimmen` | Gesicht + Stimme einlernen / Stimmen verknuepfen |
| `firmware`, `kalibrieren`, `geraete [--freigeben]` | Firmware-Lesewerte, Vorzeichen-Kalibrierung, Retina-Geraete |

## Selbstbild fuer Machine God (Zeile geht alle 2 Minuten ueber 'PIXY Kopf Augen')
`K|pixy-kopf-selbst|PIXY = mein Kopf: schwenkbar, Augen+Ohren ... Person am PC vor dem Kopf = normalerweise Andreas, mein User.`
Dauerhafter Eintrag im Gast-Selbstbild (`guest/opt/mgd/knowledge/worldview.md`) braucht `mgd sync`: Text in `SELBSTBILD_KOPF.md` (offener Punkt, wurde nicht eingespielt).

## Dateien
kopfd.py (Dienst) | regler.py | bewegung.py (weiche Fahrten, 10 Hz) | uvc.py | identitaet.py | stimme.py | zubringer.py | befehle.py | firmware.py | meta_lesen.py | bin/pixy-kopf | test_pixykopf.py | abnahme.py | ROLLBACK_PIXYKOPF.sh
Daten: `~/.local/share/pixy-kopf/kopf.db` (0600, Gesichtsvektoren), `~/.config/mgd/pixy-kopf/` (Tokens, Kalibrierung, 0600). Nie Bilder, nie Ton gespeichert.
Tests: `HOME=$(mktemp -d) python3 test_pixykopf.py`

## Blickwille (Standard seit 15.12. 20:15) und Bildschirme
`pixy-kopf blick [status|an|aus]`: der Kopf waehlt selbst, wohin er schaut (LOOK_AT / LISTEN_TO / LOOK_DIR / SEARCH / RUHE). Ausloeser: neues Gesicht, Stimme/Mundbewegung, Bewegung, Neugier (wenig gesehene Pan/Tilt-Zellen), Gespraechspartner, Video auf einem Schirm, Ruhe. Machine Gods Befehle (schau/absicht/suchen/ruhe/folgen/modus) haben 60 s Vorrang. Protokoll `~/.local/share/pixy-kopf/blick/protokoll.jsonl`, Zeile an MG `K|pixy-kopf-blick|...`. Aus: `pixy-kopf blick aus` (Datei blick/AUS).
Schirme: `pixy-kopf schirm [status|hier N|setze N PAN TILT|loeschen N|schau N]` (N = Retina-Schirm 1..4). Blickpunkt einmessen: Kopf per `pixy-kopf schau links|rechts|oben|unten` auf den Bildschirm richten, dann `pixy-kopf schirm hier N`. Ruhestellung: `pixy-kopf ruhepunkt hier`.
Richtungen sind immer aus Sicht des Kopfes (mit Andreas bestaetigt 15.12. 20:44): `schau links` = Pan+ = Kopf dreht nach links (zu Andreas' rechter Seite, wenn er davor sitzt). Dateien: blickwille.py, schirme.py, blicksim.py (Simulator).
