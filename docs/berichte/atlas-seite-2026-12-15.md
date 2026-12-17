# Atlas-Seite im Machine-God-Desk (15.12.2026)

LEDGER: mgd-atlas · autorun=nein · Stand 20:51

## Was gebaut ist

**Neue Desk-Seite „Atlas“** (Rail-Eintrag direkt nach „Willhaben“, Globus-Symbol). Sie führt die Personenprofile, das Weltmodell und die Chronik zusammen und hat drei Reiter:

- **Menschen**: Suchzeile in normaler Sprache (wechselnde Beispiele: „Frauen aus Deutschland, die Englisch sprechen“, „Gäste mit Wohnmobil 2025“, „Frauen aus Graz“, „englischsprachige Gäste“, „Gäste aus den Niederlanden“, „Geburtstag im Jänner“). Filter-Chips mit Zählern für Geschlecht, Land, Sprache, Alter, Gast, Gast im Jahr, Kanal, Ort, Interesse, Label, „Hat …“ (Telefon, E-Mail, Adresse, Fahrzeug, Notiz, Zusammenfassung, Geburtstag bald …) und Datendichte. Dazu ein Schieber „mindestens N Datenpunkte“, eine Reihenfolge-Auswahl und der Schalter **„Nur Belegtes“** (lässt alle Vermutungen weg). Mehrere Werte in einem Filter = ODER, verschiedene Filter = UND. Karten zeigen Name, Ort/Land-Kürzel, Alter, Geschlecht (vermutet ist immer gekennzeichnet), Sprachen (Vermutung aus dem Land grau mit „?“), Gast-Jahre, Datenpunkte als Balken. Ein Klick öffnet die Einzelansicht: Steckbrief, alle Angaben mit Quelle und Sicherheit, Orte, Kanäle, Interessen, Labels, Zusammenfassungen, Anzahl Nachrichten je Kanal und die letzten Kontakte (nur Datum/Kanal/Richtung, kein Inhalt), Link ins Kontaktprofil (`http://127.0.0.1:8641/profile/k/<id>`).
- **Welt**: Suche im Weltmodell (Dinge aus `ent_entitaet` inkl. Aliasse, Erwähnungen, Untereinträge), Graph-Verbindungen (`graph_nodes`/`graph_edges`), Chronik-Bausteine und Gelerntes (Volltextsuche), Anzahl passender Nachrichten-Schritte je Kanal (nur Zahlen, keine Texte), Menschen mit passendem Namen (Klick springt zu „Menschen“). Typ-Chips zum Eingrenzen. Ohne Suchwort: alle Dinge (ohne Sitzungen) und das zuletzt Gelernte.
- **Überblick**: Kacheln (Menschen, Datenpunkte, Gäste, mit Geburtsjahr, Sprache aus Nachrichten) und Balken (CSS, keine Bibliothek) für Geschlecht (angegeben/vermutet getrennt), Länder (belegt/nur Vorwahl getrennt), Sprachen (belegt/nur aus Land), Datendichte, Alter, Kanäle, Weltmodell- und Chronik-Größen. Klick auf einen Balken zeigt genau diese Menschen.

Die freie Suche versteht Geschlechts- und Sprachwörter selbst („Frauen“, „Männer“, „weiblich“, „Englisch“, „englischsprachig“, „spricht Englisch“, englisch: „women“, „men“, „who speak English“, „English-speaking“) und macht daraus Filter-Chips; der Rest geht an die bestehende Kontaktsuche (profile-ui, 8641). Läuft die Seite auf Englisch, werden ein paar englische Wörter vorher ins Deutsche übertragen (guests→Gäste, from→aus, German→deutsche …), weil die profile-ui nur Deutsch versteht. Ist die profile-ui nicht erreichbar, sucht die Brücke einfach selbst im Text (Name, Ort, Land, Labels, Interessen, Firma, Fahrzeug).

**Neue Brücke `sync/mgd_atlas.py`** (Port 8881, nur 127.0.0.1, nur Python-Standardbibliothek, NUR LESEN):
- Jede Datenbank wird mit `mode=ro` (URI) und `PRAGMA query_only` geöffnet, jede Abfrage hat eine Zeitgrenze. Keine POST-Routen (POST → 405).
- Verzeichnis im Speicher, Neuaufbau alle 10 Minuten im Hintergrund (Dauer gemessen 0,6–3 s, Speicher ~65 MB). Keine Nachrichtentexte im Speicher.
- Sprache aus Nachrichten: einfache Stoppwort-Erkennung (de, en, fr, it, es, pt, nl, pl, cs, sk, hu, sl, hr, ro, tr, ru, uk, bg) nur über Nachrichten der Person selbst (`richtung='in'`), mindestens 2 Nachrichten in der Sprache und mindestens 20 % der erkannten Nachrichten. Ergebnis als Zählung je Kontakt in `~/.local/share/profile/atlas/sprache_cache.json` (chmod 600, ohne Texte), inkrementell über die höchste gelesene Zeilennummer.
- Geschlecht: zuerst „angegeben“ (Anrede Frau/Herr/Mr/Mrs …, Titel wie Mag.a oder Berufsbezeichnungen auf -in, Notiz beginnt mit Frau/Herr), sonst „vermutet (Vorname)“ aus `vornamen_geschlecht.json` (wird bei jedem Neuaufbau neu gelesen), sonst „unbekannt“.
- Land nur aus Belegen: Adresse, Staatsangehörigkeit, Geburtsort, Telefonvorwahl (als solche gekennzeichnet). Keine Herkunftsvermutung aus Namen oder Aussehen.
- Listen enthalten keine Telefonnummern und keine E-Mails; Kontakte, deren Name eine E-Mail-Adresse ist, heißen in Listen „[E-Mail]“. Telefon/E-Mail nur in der Einzelansicht. Dort werden IBAN, Karten- und lange Nummern sowie Werte nach Passwort/PIN/Code/WLAN/Ausweis/Konto zusätzlich maskiert; Rohnotizen und Nachrichtentexte werden nie ausgegeben.
- Origin- und Host-Prüfung wie bei der Willhaben-Brücke (nur Desk-Origins, nur loopback).
- Routen: `/atlas/status`, `/atlas/suche`, `/atlas/person?id=`, `/atlas/welt?q=&typ=`, `/atlas/ueberblick`.

**Start**: `bin/mgd` hat jetzt `atlas_up`/`atlas_down` (in `bridges_up`, `cmd_open` und `cmd_down`), Port über `MGD_ATLAS_PORT` (Standard 8881). Vorschlags-Unit `sync/mgd-atlas.service` liegt bei, ist **nicht** installiert und nicht aktiviert. Die Brücke läuft jetzt (PID in `~/mgd/eos/run/atlas.pid`, nice 10).

**Auslieferung**: atlas.js, atlas.test.js, app.js und build.py in die Kopie `~/mgd/desk-ui-20261215b` übernommen und dort gebaut. Der Desk-Dienst liefert die neue Seite sofort aus; **kein Neustart von mgd-desk.service nötig gewesen**.

## Messwerte (gemessen, nicht behauptet)

1. **Tests**
   - `python3 -m pytest -q tests/test_mgd_atlas.py` → `16 passed in 1.17s` (eigene Test-Datenbanken + Schein-profile-ui; prüft u. a., dass die Test-DBs danach bitgleich sind, Cache 600 ohne Texte, keine Telefon/Mail in Listen, Maskierung, 403/405/404).
   - `node desk/src/<x>.test.js` für alle 15 Dateien grün: `ATLAS_TESTS_OK`, BRAIN, DEVICES, INTRO2, INTROSOUND, INTRO, LAGE, MD, OMNI, PALETTE, SETUP, STORE, STYLE, VOCAB, `WILLHABEN_TESTS_OK`.
   - `tests/t_up_bridges.sh` → `UP-BRIDGES-OK`, `tests/t_open_bridges.sh` → `OPEN-BRIDGES-OK` (die Meldung „atlas_up: Kommando nicht gefunden“ dort ist dieselbe wie schon vorher bei wh_up: der Test stubbt nur die älteren Brücken).
2. **Echte Zahlen** (`curl -s 127.0.0.1:8881/atlas/ueberblick`): 7147 Menschen, 137 694 Datenpunkte, Geschlecht w 2430 / m 2745 / unbekannt 1972 (davon nur 70 w und 28 m angegeben, der Rest aus dem Vornamen vermutet), 949 Gäste, 473 mit Geburtsjahr, 581 ohne Land, Sprache aus Nachrichten bei 1348 Menschen erkannt, Vornamenliste derzeit 2001 Namen. Weltmodell: 786 Dinge, 167 Graph-Knoten, 140 Kanten; Chronik: 3577 Bausteine, 1969 Lernschritte, 82 747 Nachrichten-Schritte.
   - Suchen (nur Zähler): `land=DE&geschlecht=w` → 212; dasselbe mit „Nur Belegtes“ → 1; „Frauen aus Deutschland, die Englisch sprechen“ → 4; „Gäste mit Wohnmobil 2025“ → 199; „englischsprachige Gäste“ → 108; „Frauen aus Graz“ → 299; englisch „women from Germany who speak English“ → 4. Antwortzeiten 0,03–0,3 s, Weltmodell 0,08–0,5 s.
3. `curl -s 127.0.0.1:8867/ | grep -c MGAtlas` → **4**. Im eingebauten Browser (nur Seitentext gelesen, keine Bildschirmfotos) geprüft: Seite lädt mit 7147 Menschen, 50 Karten, 12 Filtergruppen; die Beispielsuche macht „Frauen“ und „Englisch“ zu Chips, „aus Deutschland“ geht an die Kontaktsuche (4 Treffer); Einzelansicht mit allen Abschnitten und Profil-Link; Überblick mit 7 Abschnitten und 63 Balken; Welt-Suche „SeiMensch“ liefert Einträge.
4. Fremder Origin → **403** (Desk-Origin → 200, fremder Host → 403, POST → 405).

## Dateien (sha256)

| Datei | sha256 |
| --- | --- |
| `sync/mgd_atlas.py` (neu) | `130da0a1282db934353e49efd76926488d338fb723c4eb8f9af54c6f3e5db01a` |
| `sync/mgd-atlas.service` (neu, Vorschlag) | `ae8aca3aa6a62fa1a488e62630355d2c13150795872867d953067822c6d65546` |
| `desk/src/atlas.js` (neu, auch in der Kopie) | `d4aabee13364476ca30a758f244cd82499bbd4148c32c7d1492b5bdc667827db` |
| `desk/src/atlas.test.js` (neu) | `7b2354bf066326319ca75e007165a002031b13749017d81bb7ce76c63f496d00` |
| `tests/test_mgd_atlas.py` (neu) | `a24b04bc4cf8708ac61f872a37345e6bdcff1227ea2d65244542fe6d2a490f41` |
| `desk/src/app.js` (geändert, auch in der Kopie) | `d87b348d5829eb22a96dfc6877d2ca5d69eb10d9266dad7231ae1cf937eb8849` |
| `desk/build.py` (geändert, auch in der Kopie) | `8c649ec08f58bd46c1a69e83b7cb62d6e2da2304c1a5a0432dd960acba7793e9` |
| `bin/mgd` (geändert) | `646ad09ddf73961f290c288e4163d2b1e142772bfb2c7a9f66f5e96cdfc54101` |
| `desk/index.html` (neu gebaut) | `77a96096e7183e1e107c16cde76244537f7557415367e8333506953903287027` |
| `~/mgd/desk-ui-20261215b/index.html` (neu gebaut, wird ausgeliefert) | `aadc9b17656517af481b7dd439e89730fd816856c4b0fc251c0c3807558df596` |

Eigene Datei außerhalb des Repos: `~/.local/share/profile/atlas/sprache_cache.json` (600, nur Zählungen je Kontakt-Nummer). `shell.html` musste nicht geändert werden. In profile.db, unified.db und chronik.db wurde nichts geschrieben.

## Rückweg

Im Repo `~/entityos-mgd`:
- `desk/src/app.js.bak-vor-atlas-20261215` → `desk/src/app.js`
- `desk/build.py.bak-vor-atlas-20261215` → `desk/build.py`
- `desk/index.html.bak-vor-atlas-20261215` → `desk/index.html`
- `bin/mgd.bak-vor-atlas-20261215` → `bin/mgd`
- neue Dateien löschen: `sync/mgd_atlas.py`, `sync/mgd-atlas.service`, `desk/src/atlas.js`, `desk/src/atlas.test.js`, `tests/test_mgd_atlas.py`

In der ausgelieferten Kopie `~/mgd/desk-ui-20261215b`:
- `src/app.js.bak-vor-atlas-20261215`, `build.py.bak-vor-atlas-20261215`, `index.html.bak-vor-atlas-20261215`, `skin/classic.css.bak-vor-atlas-20261215`, `skin/classic.js.bak-vor-atlas-20261215` jeweils zurückkopieren; `src/atlas.js` und `src/atlas.test.js` löschen. Kein Dienst-Neustart nötig (der Desk liest die Datei bei jeder Anfrage).

Brücke beenden: `kill $(cat ~/mgd/eos/run/atlas.pid)` (oder `mgd down`); optional `~/.local/share/profile/atlas/sprache_cache.json` löschen.

## Grenzen

- **Geschlecht ist fast immer vermutet**: nur 98 Menschen haben eine Anrede oder weibliche Berufsbezeichnung. Alles andere kommt aus dem Vornamen (Liste noch im Aufbau: 2001 von 2457 Vornamen beim letzten Lauf; die Brücke liest sie alle 10 Minuten neu). Männliche Berufsbezeichnungen werden bewusst nicht als „männlich“ gewertet (könnten neutral gemeint sein). Mehrdeutige Vornamen („u“) bleiben unbekannt.
- **Sprache aus Nachrichten** gibt es nur für die 1348 Menschen mit genug eigenen Nachrichten (fast alle WhatsApp); bei den übrigen steht entweder eine angegebene Sprache (18 Kontakte) oder nur die Vermutung aus dem Land. Die Stoppwort-Erkennung ist grob: kurze Nachrichten werden nicht gewertet, sehr ähnliche Sprachen (Kroatisch/Slowenisch/Serbisch, Tschechisch/Slowakisch) können verwechselt werden. E-Mail-Antworten mit zitiertem Text von Andreas könnten mitgezählt werden.
- **Land**: Bei 5401 Österreich-Treffern sind nur 2507 belegt, der Rest stammt aus der Telefonvorwahl (mit „Nur Belegtes“ ausblendbar). 581 Menschen haben gar kein Land.
- **Alter** nur bei 473 Menschen (Geburtsjahr bekannt). **Interessen** sind in der Profil-DB fast leer (8 Einträge), der Filter bleibt daher meist leer.
- **Kanal** zählt nur echte Wege: angegebene oder bestätigte Kanäle und Plattformen mit echtem Nachrichtenverkehr. Bloße „WhatsApp-Kandidaten“ aus einer Telefonnummer zählen nicht.
- Die freie Suche übernimmt von der Kontaktsuche höchstens 2000 Treffer (10 Seiten à 200); darüber wird ein Hinweis angezeigt. Die profile-ui meldet selbst „veraltet“ (Datenstand 13.12.), ihre Treffer können also ein paar Tage hinterherhinken; die Atlas-Filter selbst arbeiten auf dem frischen Stand.
- Datenpunkte zählen jede Nachricht als Punkt; Vielschreiber stehen dadurch oben. Die Balken sind deshalb logarithmisch.

## Offene Punkte

- **Vorhandener Fehler in der Desk-Kopie (nicht von mir verursacht, unverändert)**: `python3 build.py` in `~/mgd/desk-ui-20261215b` bricht am Ende ab, weil dort `../guest/opt/mgd/assets/android.js` fehlt; `skin/android.js` in der Kopie ist deshalb schon seit 19:11 (Willhaben-Auslieferung) 0 Byte. `index.html` und `skin/classic.*` werden vorher korrekt geschrieben. Betrifft nur die Android-Werkbank-Ansicht der Kopie; Lösung wäre, `~/entityos-mgd/guest/opt/mgd/assets/android*.{js,css}` neben die Kopie zu legen oder den Pfad in der Kopie anzupassen — nicht angefasst, weil außerhalb des Auftrags.
- Die Desk-Kopie hat eine ältere `src/setup.js` als das Repo (15:45 gegen 16:27); ich habe dort bewusst nur atlas.js, atlas.test.js, app.js und build.py ersetzt, damit die ausgelieferte Setup-Seite unverändert bleibt.
- `sync/mgd-atlas.service` einspielen, falls die Brücke nach einem Neustart ohne `mgd up` laufen soll (Anleitung steht in der Datei).
- Beobachtet im eingebauten Browser bei 1024 px Breite: die geöffnete Modulbühne liegt über der Rail, ein Klick auf einen Rail-Eintrag kommt dann nicht an (auch bei „Willhaben“). Vermutlich Absicht des schmalen Layouts (Rail über das Menü öffnen), nicht weiter untersucht.
