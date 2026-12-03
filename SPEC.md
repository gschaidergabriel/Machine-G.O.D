# FAS Claycode 3 · Sprachspezifikation 1.0.0

## Zeichensatz und Wörter

Ein Wire-Programm besteht aus 1 bis 1.024 unmittelbar aneinandergereihten ASCII-Tripeln. Großes `A`, Leerzeichen, Zeilenenden und typografische Ersatzzeichen lösen einen Fehler aus. Der Punkt ist ein vollwertiges Zeichen. In der Lesefassung trennen Leerraum und Zeilenwechsel die Wörter. Ein `#` eröffnet dort einen Kommentar bis zum Zeilenende. Opcodes stehen in Großbuchstaben.

Operandentripel haben je nach Position eine andere Bedeutung als Opcodes. Die Ziffernfolge `a . 0` steht in dieser Reihenfolge für die Werte 0, 1, 2. Das Tripel der Ziffern `x y z` hat den Wert `9x + 3y + z`. Alle 27 Tripel sind an einer Operandenposition gültig. Beispielsweise hat `@failure` den Wert 2. Das Programm `SAY @failure` besteht aus `..0` und `aa0`, also `..0aa0`.

## Grammatik der Lesefassung

```ebnf
program    = [ "IF_TEST_FAIL" ], block, EOF ;
block      = statement, { statement } ;
statement  = action
           | "IF", condition, block, [ "ELSE", block ], "END"
           | "REPEAT", count, block, "END" ;
condition  = "FAILED" | "PASSED" | "HAS_VERIFIED"
           | "KNOWN", ref | "HEARD", ref
           | "NOT", condition | ("AND" | "OR"), condition, condition ;
action     = "RESTORE" | "CHECKPOINT" | "RECORD_FAILURE" | "SKIP"
           | ("REMEMBER" | "RECALL" | "SAY"), ref ;
ref        = "@", (concept_name | unsigned_0_to_26) ;
count      = unsigned_0_to_26 ;
```

Zahl und Konzeptname schließen direkt an das `@` an. Zahlen sind dezimal, genau `0` oder ohne führende Null. Im Wire-Format fordert die Grammatik für jeden Operanden genau ein Tripel an. Präfixbedingungen haben eine feste Stelligkeit. Jedes allgemeine `IF` und jedes `REPEAT` benötigt sein eigenes `END`. Jeder angegebene Zweig enthält mindestens eine Anweisung. `SKIP` drückt eine leere Wirkung aus.

Der historische Anfang `IF_TEST_FAIL` darf als erstes Wort genau einmal vorkommen. Er bindet den gesamten nachfolgenden Block bis zum Programmende und rendert FES-001 bytegetreu. Für Bedingungen mit einem eigenen `ELSE` wird das allgemeine `IF` benutzt. Bedingungen werden beim Betreten ausgewertet. `AND` und `OR` verwenden Kurzschlussauswertung. `REPEAT 0` überspringt einen vollständig geprüften Block. Die maximale Schachtelung beträgt 24 Ebenen gemäß Parser. Die Laufzeit zählt Anweisungen und ausgewertete Prädikate, maximal 4.096 pro Lauf.

## Festes Codebuch

| Wire | Lesefassung | Wirkung oder Wert | Erforderliche Capability |
| --- | --- | --- | --- |
| `aaa` | `END` | Schließt den innersten expliziten Block | – |
| `aa.` | `ELSE` | Beginnt den Alternativzweig | – |
| `aa0` | `IF p` | Führt einen Zweig gemäß `p` aus | – |
| `a.a` | `FAILED` | Der Eingangstest hat Status `fail` | – |
| `a..` | `HAS_VERIFIED` | Die Liste verifizierter Revisionen ist gefüllt | – |
| `a.0` | `IF_TEST_FAIL` | Historische Bedingung mit Geltung bis Programmende | – |
| `a0a` | `NOT p` | Negation | – |
| `a0.` | `AND p q` | Konjunktion | – |
| `a00` | `OR p q` | Disjunktion | – |
| `.aa` | `RESTORE` | Setzt die aktuelle Revisions-ID auf die zuletzt verifizierte Revision | `checkpoint.restore` |
| `.a.` | `CHECKPOINT` | Vermerkt die aktuelle Revision nach passendem, bestandenem Test als zuletzt verifiziert | `checkpoint.save` |
| `.a0` | `REPEAT n` | Führt den Block `n` Mal aus | – |
| `..a` | `REMEMBER @r` | Bindet das Konzept an die Eingangs-Test-ID | `memory.write` |
| `...` | `RECALL @r` | Liefert den gespeicherten Beleg oder `null` als Trace-Ereignis | `memory.read` |
| `..0` | `SAY @r` | Hängt die Konzeptnummer an den lokalen Postausgang an | `message.emit` |
| `.0a` | `KNOWN @r` | Das Konzept ist im übergebenen Gedächtnis belegt | `memory.read` |
| `.0.` | `HEARD @r` | Das empfangene Konzept stimmt mit `@r` überein | – |
| `.00` | `SKIP` | Protokollierter Schritt ohne Zustandsänderung | – |
| `0aa` | `PASSED` | Der Eingangstest hat Status `pass` | – |
| `0a.` | `RECORD_FAILURE` | Vermerkt ID und Revision eines fehlgeschlagenen Eingangstests | `memory.write` |

### Konzeptwerte

| Wert | Konzept | Wert | Konzept | Wert | Konzept |
| ---: | --- | ---: | --- | ---: | --- |
| 0 | recovery | 9 | recall | 18 | novelty |
| 1 | checkpoint | 10 | hypothesis | 19 | conflict |
| 2 | failure | 11 | context | 20 | test |
| 3 | success | 12 | handoff | 21 | workspace |
| 4 | memory | 13 | ready | 22 | broadcast |
| 5 | grid | 14 | busy | 23 | uptake |
| 6 | observation | 15 | retry | 24 | reentry |
| 7 | evidence | 16 | uncertain | 25 | abstain |
| 8 | verification | 17 | stable | 26 | quiet |

## FES-Kompatibilität

Die Originalfragmente einschließlich Rand-Leerzeichen ergeben beim Aneinanderfügen genau diese Referenz. Die englische Ausgabe des CLI ist für den Originalsatz hinterlegt. Für beliebige Programme ist die kanonische Lesefassung die verlustfrei umkehrbare Darstellung.

```text
If a test fails, restore the last verified checkpoint and record the failure in memory.
```

## Nachrichten, Zustand und Replay

Das Basis-Paket enthält genau `namespace`, `version`, `book_sha256`, `wire`, `wire_sha256` und `ast_sha256`. Namespace und Version lauten `fas.claycode3` und `1.0.0`. Die Installation vergleicht den SHA-256 der exakten Codebuchdatei mit dem fest eingebauten Releasewert. Der Decoder lehnt fremde Versionen, unbekannte oder doppelte JSON-Felder, fehlende Operanden und falsche Prüfsummen ab. Doppelte Felder erkennt der JSON-Eingang, bevor ein Python-Dictionary entsteht. SHA-256 dient hier dem Inhaltsabgleich. Eine Herkunftsauthentifizierung erfordert einen authentifizierten Transport des aufrufenden Systems.

Für strukturierte Hashes gilt die kompakte, nach Schlüsseln geordnete JSON-Ausgabe mit ASCII-Escapes und ohne Abschlusszeile. Der AST serialisiert jede Anweisung als `[opcode_name, args, body, else_body]`. Referenzen und Wiederholungszahlen sind Integer. Die Programmwurzel ist eine Sequenz. Der Wire-Hash umfasst die nackten ASCII-Bytes.

| Zustandsfeld | Vertrag |
| --- | --- |
| `revision` | Aktuelle symbolische Revisions-ID |
| `verified` | Eindeutige verifizierte Revisions-IDs, älteste zuerst. `CHECKPOINT` verschiebt einen erneut bestätigten Eintrag ans Ende. |
| `test` | Extern gelieferte Beobachtung mit `id`, `revision` und `status` aus `pass`, `fail`, `unknown`. Sie bleibt für die Dauer des Laufs fest. |
| `heard` | Empfangenes Konzept als Integer 0–26 oder `null` für Stille |
| `memory` | Abbildung von Konzeptnamen auf die zuletzt gespeicherte Beleg-ID |
| `failures` | Liste von Paaren aus Test-ID und fehlgeschlagener Revision. Gleiche Paare werden einmal eingetragen. |
| `outbox` | Folge ausgegebener Konzeptnummern |

IDs haben 1 bis 96 ASCII-Zeichen aus Buchstaben, Ziffern, Unterstrich, Bindestrich, Punkt und Doppelpunkt. Verlaufslisten sind auf je 4.096 Einträge begrenzt. Der Aufrufer liefert den Ausgangszustand und die Berechtigungen. Die VM prüft die benötigten Rechte für das ganze Programm, auch für übersprungene Zweige. Sie interpretiert in einer Kopie. Ein Fehler verwirft den ganzen Lauf.

Das Receipt bindet die Hashes von Interpreterquellen, Codebuch, Programm, AST, Ein- und Ausgangszustand sowie Eingangstest, Berechtigungen, Budget, Schrittzahl und Ereignisse. `replay` berechnet es aus Paket und Ausgangszustand unter den separat übergebenen Rechten neu. Gleiche Eingaben führen auch nach einem Prozessneustart zu demselben Receipt. Ein verändertes Interpreter-Release kann anhand des Quellhashs ein früheres Receipt erkennen. Für dessen exakte Wiederholung ist die frühere Implementierung erforderlich.

## Einbettung in FranKenstein oder GRID

```python
from fas import assemble, packet, run

message = packet(assemble("IF HEARD @failure REMEMBER @failure ELSE SKIP END"))
result = run(message, snapshot, allow=["memory.write"])  # snapshot wie examples/state.json
new_snapshot = result["state"]
receipt = result["receipt"]
```

Ein Adapter bildet ein extern bestätigtes Ereignis und die zum Host gehörenden Revisions-IDs auf diesen Snapshot ab. Er erhält den neuen Zustand und das Receipt als Daten zurück. Die Anwendung entscheidet, welche Ergebnisse sie persistiert. Die mitgelieferten Versuche verwenden synthetische Zustände. Im Sinn der GRF ist der Snapshot `R`, die Eingangsbeobachtung `E` und der Interpreter eine kleine, definierte Übergangsfunktion `F`. Das Projekt abstrahiert damit einen Ausschnitt der dokumentierten Architektur.

Optional projiziert `fas.context.activation` belegte Konzeptgewichte auf 27 feste Achsen. Das Ergebnis enthält Quelle und relatives Gewicht pro aktivem Konzept sowie Entropie in Bits und normiert auf `log2(27)`. Die Projektion hat einen eigenen Aufruf. Die Programmbedeutung ergibt sich in jedem Lauf allein aus Grammatik und gebundenem Wörterbuch.

## Wiederkehrende Programme als eigene Wörter

`fas.lexicon.learn` nimmt Tripel aus Basispaket, Ausgangszustand und Receipt entgegen und wiederholt jeden Lauf unter Rechten des Aufrufers. Für jede Programmfolge zählt es verschiedene Eingangs-Ereignis-IDs. Es sortiert belegte Kandidaten nach geschätzter Byteersparnis abzüglich ihrer Eintragskosten, bei Gleichstand nach Wire-String. Mindestens zwei unterschiedliche Ereignisse und positiver marginaler Gewinn sind nötig. Bis zu sieben Vorschläge erhalten reservierte Tripel. Der gemeinsame Manifestkopf wird im Kostenbericht zusätzlich verrechnet.

`shorten` ersetzt ein bekanntes vollständiges Programm durch ein Wort im separaten Nachrichtenformat `fas.phrase/1`. Neue Zusammensetzungen verwenden das normale Basispaket. Beide Seiten wählen denselben Manifesthash lokal. `expand` prüft Manifest, Wort und AST-Hash und stellt das exakte Basispaket wieder her. Die Kernsprache ignoriert fremde Lexika und weist die sieben reservierten Tripel an Opcode-Positionen zurück. Operanden bleiben in allen Fällen dreiwertig codiert.

```python
from fas.lexicon import learn, shorten, expand

learned = learn(episodes, allow=caller_grants)
manifest, pin = learned["manifest"], learned["sha256"]
frame = shorten(wire, manifest, expected_hash=pin)
base_packet = expand(frame, manifest, expected_hash=pin)
result = run(base_packet, snapshot, allow=caller_grants)
```
