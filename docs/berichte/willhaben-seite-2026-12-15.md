# Willhaben-Seite im Machine God Desk (2026-12-15)

## Was gebaut wurde
Neue native Desk-Seite "Willhaben" (Rail-Eintrag nach "Geraete", vor dem versteckten `chromeset`; die Alt+1..9-Belegung bleibt unveraendert, da der Eintrag Index 10 hat).
12 Bereiche: Kopf-Lage (1 Satz) + Aktualisieren + Links (Chats, eigene Anzeigen); Wache (Modus 4 Knoepfe mit Rueckfrage, Timer, letzter Lauf, Sendungen 24 h, Probelauf, Testfaelle);
Sperrliste + Nur-melden-Inserate (add/del, Rueckfrage, .bak mit Zeitstempel, Kommentare bleiben); Abholfenster (+ "Sofort aus", .bak); Altchat-Nachlader (an/aus);
Willhaben+WhatsApp kombinieren (an/aus + Vorschau = `wh-kombinieren trocken`); Herkunft KI/Andreas (`wh-herkunft --datei`, letzte 12 Zeilen); Wunschliste + Interessen-Tracker (Timer, letzte Treffer mit Link);
Profil-Feed (Timer, Zeilen); Termine und Kontakte (Info + "Kommende Termine laden" = `willhaben-termin.py tag`, 7 Tage, nur lesend); Inserat deaktivieren (nur Probe, kein --ja); Protokoll (wache/altchats/kombinieren, je 40 Zeilen).
Host-Brucke `sync/mgd_willhaben.py` (stdlib, 127.0.0.1:8880): feste Whitelist, Modus nur aus fester Liste, ID nur 6-12 Ziffern, Listeneintrag 1-80 Zeichen ohne Zeilenumbruch/#, jeder Aufruf mit Timeout,
POST nur mit Origin des Desk + `X-MGD: 1` + Loopback-Host (GET ohne Header erlaubt, damit curl geht; CORS nur fuer erlaubte Origins inkl. 8867). Jobs (Probelauf/Testfaelle/Vorschau) im Hintergrund, einer zugleich, Zeitlimit, Probelauf/Probe nur wenn `lauf.lock` frei.
Schreibt nie Nachrichten, ruft `willhaben-wache` nur mit --status/--modus/--dry-run/--testfaelle auf, `willhaben-deaktivieren.py` nur mit ID (ohne --ja), keine Timer-Aenderung, Browser-Profil unberuehrt.

## Dateien (sha256)
Neu:
- desk/src/willhaben.js                 26cf6d72e22d097af370f66a0089282414b50b26aec2f0d71c017bf46c03e808
- desk/src/willhaben.test.js            52655552945029dfbfdecd96bb3637a52db24818a7dc1f951b16c08d558d552b
- sync/mgd_willhaben.py                 c855291cc51dcf74f7cccd7a29df366fbe7e4a322409cf52e5b19b2b3d22f289
- sync/test_mgd_willhaben.py            78bc197a637d42b3aa408d324a404034d5e879e4afa49cc5d1a49fb1a3e26bba
- sync/mgd-willhaben.service (Vorschlag, NICHT aktiviert) 39cc0f99ef4de5179ce48a26cad0136837d69895e02595b5238069a2cf527114
Geaendert (minimal, je .bak-vor-willhaben-20261215 daneben):
- desk/src/app.js (nav_wh de/en, Icon `willhaben`, GRAD, VIEWS-Eintrag `wh`, openMod-Zweig)  6bac3dfea0f42e8388c206c58b2d015a561b015e80fed1dfa6c63d9c1046488c  (alt 4045e355...)
- desk/build.py (willhaben.js in die Kette hinter devices.js)  439fe21deb69bebba953fb9be6f6dafb158b3dcb96117787180dc1293d29a99b  (alt 73e900c8...)
- bin/mgd (WHPORT, wh_up/wh_down, in bridges_up, down, open)  3a2135d1d28dcffa3b54b2e03e4fc34c4c982813b86c8c57f6c945206334dee7  (alt 9d161a29...)
- desk/index.html (Build)  dcd63a1d6fde263119e7b46b6c072e22fbe41b7a4dfd877927be6779072dd4f2  (alt ecffede4..., .bak vorhanden)
Ausgeliefertes Desk-Verzeichnis (laeuft auf 8867 aus einer KOPIE, nicht aus dem Repo): ~/mgd/desk-ui-20261215b
- index.html neu gebaut (0df81d76...), src/willhaben.js, src/willhaben.test.js, src/app.js, build.py kopiert; Sicherungen index.html.bak-vor-willhaben-20261215 (763c06e6...), src/app.js.bak-vor-willhaben-20261215, build.py.bak-vor-willhaben-20261215. src/setup.js dort blieb unberuehrt (anderer Stand als im Repo, anderer Zweig).

## Tests
- `node desk/src/willhaben.test.js` exit 0 (WILLHABEN_TESTS_OK): parseWache, lastRun, parseSwitch, lage (de/en), timerLine, validId/validEntry, DE/EN-Schluessel gleich, nur textContent, ES5, kein --ja, in app.js verdrahtet, im Build.
- Alle 14 `desk/src/*.test.js`: exit 0.
- `python3 -m unittest test_mgd_willhaben` (sync/): 14 Tests OK, exit 0 (GET-Endpunkte, POST ohne X-MGD/Origin/falsche Origin = 403, Modus ruft genau `--modus <m>`, ungueltige Modi fuehren nichts aus, Listen-Aenderung legt .bak an und erhaelt Kommentare, Fehleingaben schreiben nichts, Abholfenster aus mit .bak, Probe nur Ziffern und nie --ja, Jobs im Hintergrund, Sperre bei laufender Wache).
- `test_mgd_setup` weiter OK (3 Tests); `python3 desk/build.py` exit 0.
- Browser-Test (DOM, keine Screenshots): echte Seite auf 8867 -> Rail-Eintrag klickbar, alle 12 Karten mit echten Daten; Bedienung (Modus, Listen, Abholfenster, Schalter, Jobs, Probe, Termine, Protokoll) gegen ATTRAPPEN-Brucke auf Port 8890 geprueft, echte Dateien unveraendert (modus `voll`, sperrliste.txt sha256 f48a7329..., manuell_inserate.txt 36a01993..., abholfenster.json 21efb8b8..., alle ohne .bak-Neuanlage). Kein Ueberlauf bei 1400 und 520 px Breite.

## Live-Probe (nur lesend, echte Daten)
`curl -s 127.0.0.1:8880/willhaben/status` (1,0 s):
- wache.text: Modus: voll | Sperrliste: Margret, Christoph, Alexander, Rim, Frau Alice | Manuelle Inserate: Anhaengerverleih | Chats im Zustand: 77 | Sendungen letzte 24h: 0 | letzte Zeile "2026-12-15 19:00:13 Lauf ok (voll)..." | Timer: active
- altchats: Schalter AN, Halt nein, Pause keine, 72 Schritte; kombinieren: Schalter an, heute 0 (Limit 5); herkunft: 107 Eintraege
- abholfenster: vorhanden, nicht aktiv (Fenster 08./09.12. vorbei), Ort Puntigam
- timer: willhaben-wache active (naechster 19:10), wunschliste "activating" (laeuft seit 18:20), interessen letzter Lauf 18:40; profilfeed 1960 Zeilen
- treffer: wunschliste 545 gesamt, interessen 266 gesamt (mit Willhaben-Links)
- `curl -X POST ... /willhaben/modus` ohne X-MGD/Origin -> HTTP 403; echter Modus danach weiter `voll`.
Ausgeliefert: `curl 127.0.0.1:8867/` -> HTTP 200, enthaelt `id: 'wh', icon: 'willhaben', k: 'nav_wh', kind: 'mod'` und MGWillhaben.
Bruecke laeuft dauerhaft: python3 -I sync/mgd_willhaben.py serve 8880 (pid 1052066, Pid-Datei ~/mgd/eos/run/willhaben.pid, Log willhaben.log im selben Ordner). Beim naechsten `mgd up/open` startet `wh_up` sie, wenn sie fehlt.

## Rueckweg
- app.js, build.py, bin/mgd, desk/index.html: jeweils `<datei>.bak-vor-willhaben-20261215` zurueckkopieren; neue Dateien (willhaben.js, willhaben.test.js, mgd_willhaben.py, test_mgd_willhaben.py, mgd-willhaben.service) loeschen.
- Ausgeliefert: ~/mgd/desk-ui-20261215b/index.html.bak-vor-willhaben-20261215 -> index.html (und src/app.js, build.py je .bak).
- Bruecke stoppen: `kill $(cat ~/mgd/eos/run/willhaben.pid)`.

## Offene Punkte / Hinweise
1. `sync/mgd_setup.py` (Port 8879) kennt in ORIGINS nicht 8867 (Standard `MGD_DESK_PORT` dort 8874): Die Telegram/WhatsApp/Browser-Seiten koennten aus dem Desk auf 8867 per CORS scheitern. Nicht angefasst (anderer Auftrag), bitte pruefen.
2. Ausgeliefert wird aus einer Kopie (~/mgd/desk-ui-20261215b), nicht aus ~/entityos-mgd/desk. Spaetere Repo-Builds muessen wieder dorthin kopiert werden, sonst fehlt der Eintrag; der Repo-Stand von setup.js weicht dort ab.
3. Probelauf (`--dry-run`), Testfaelle, Vorschau "kombinieren" und Anzeigen-Probe wurden NICHT live ausgefuehrt (Browser/Pool), nur gegen Attrappen; auf der echten Seite erst beim ersten Klick durch Andreas.
4. "Abholfenster wieder einschalten" gibt es bewusst nicht (nur ueber Machine God im Chat).
5. Systemd-Unit liegt nur als Vorschlag in sync/mgd-willhaben.service.
