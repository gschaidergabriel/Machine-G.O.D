CREATE TABLE active_turns(session_id TEXT PRIMARY KEY REFERENCES sessions(session_id),user_id TEXT NOT NULL REFERENCES users(user_id),turn_id TEXT NOT NULL UNIQUE REFERENCES turns(turn_id),episode_id TEXT NOT NULL UNIQUE REFERENCES workspace_episodes(episode_id),causal_id TEXT NOT NULL UNIQUE,generation INTEGER NOT NULL,resource_refs TEXT NOT NULL DEFAULT '[]',effect_id TEXT REFERENCES effects(effect_id),outcome TEXT,workspace_selected INTEGER NOT NULL DEFAULT 0,started_at REAL NOT NULL);
CREATE TABLE anreicherung (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            artikel_id   TEXT NOT NULL,
            quelle_url   TEXT,
            art          TEXT,
            auszug       TEXT,
            geholt_am    TEXT,
            hash         TEXT
        );
CREATE TABLE architekt_engine_log(log_id TEXT PRIMARY KEY,ts REAL NOT NULL,prozess TEXT NOT NULL,engine TEXT NOT NULL,bahn TEXT,modell TEXT,glm_fehlgeschlagen_grund TEXT,dauer_ms REAL);
CREATE TABLE architekt_engine_zustand(id INTEGER PRIMARY KEY CHECK(id=1),glm_bestaetigt INTEGER NOT NULL DEFAULT 0,serie_fehler INTEGER NOT NULL DEFAULT 0,zuletzt_aktualisiert REAL);
CREATE TABLE artikel (
            id TEXT PRIMARY KEY,
            art TEXT NOT NULL,
            titel TEXT,
            quelle TEXT,
            quell_hash TEXT,
            datum TEXT,
            metadaten TEXT,       -- JSON, verbatim source metadata
            offene_fragen TEXT,   -- JSON array
            belegt INTEGER,
            erzeugt_am TEXT
        , duenn INTEGER DEFAULT 0, zuletzt_bearbeitet TEXT, zeitquelle TEXT, wirt TEXT, zuletzt_von TEXT, von_quelle TEXT, logical_id TEXT, id_quelle TEXT, epistemic_class TEXT, status TEXT, scope TEXT, tags TEXT, konfidenz REAL, projekt TEXT, projekt_art TEXT, sphaere TEXT, herkunft TEXT DEFAULT 'gemessen' CHECK (herkunft IN ('gemessen','nutzer')), verfallen INTEGER DEFAULT 0, protected INTEGER DEFAULT 0);
CREATE TABLE artikel_sphaere (
            artikel_id TEXT NOT NULL,
            sphaere TEXT NOT NULL,
            beleg TEXT,
            PRIMARY KEY (artikel_id, sphaere)
        );
CREATE TABLE artikel_suchtext (
                id INTEGER PRIMARY KEY,
                artikel_id TEXT NOT NULL UNIQUE,
                titel TEXT,
                text TEXT,
                blase TEXT,
                indiziert TEXT NOT NULL
            );
CREATE TABLE bahn_lage (
        schluessel TEXT PRIMARY KEY, wert TEXT NOT NULL, zeit TEXT NOT NULL);
CREATE TABLE bahn_lauf (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        zeit TEXT NOT NULL, art TEXT NOT NULL, bahn TEXT, modell TEXT,
        ziel_id TEXT, dauer_ms REAL, http INTEGER,
        token_ein INTEGER, token_aus INTEGER,
        ergebnis TEXT NOT NULL,        -- angenommen | verworfen | fehler
        pruefung TEXT,                 -- warum verworfen
        antwort TEXT
    );
CREATE TABLE bahn_livestreak(
  bahn TEXT PRIMARY KEY,
  serie INTEGER NOT NULL DEFAULT 0,
  zuletzt_fehler REAL,
  zuletzt_ergebnis TEXT
);
CREATE TABLE bahn_nutzung(
  bahn TEXT NOT NULL,
  prozess TEXT NOT NULL,
  tag TEXT NOT NULL,
  anfragen INTEGER NOT NULL DEFAULT 0,
  token INTEGER NOT NULL DEFAULT 0,
  fehler INTEGER NOT NULL DEFAULT 0,
  zuletzt REAL NOT NULL,
  PRIMARY KEY(bahn, prozess, tag)
);
CREATE TABLE bearbeitung (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        artikel_id TEXT NOT NULL,
        feld TEXT NOT NULL,
        alt_wert TEXT,
        neu_wert TEXT,
        autor TEXT,
        zeit TEXT NOT NULL,
        herkunft TEXT NOT NULL DEFAULT 'nutzer' CHECK (herkunft = 'nutzer')
    );
CREATE TABLE causal_episodes(causal_id TEXT PRIMARY KEY,episode_id TEXT REFERENCES workspace_episodes(episode_id),effect_id TEXT REFERENCES effects(effect_id),observation_turn_id TEXT REFERENCES turns(turn_id),outcome_hash TEXT,credit REAL NOT NULL DEFAULT 0,reentered INTEGER NOT NULL DEFAULT 0,ts REAL NOT NULL);
CREATE TABLE checkpoints(checkpoint_id TEXT PRIMARY KEY,ts REAL NOT NULL,state_hash TEXT NOT NULL,note TEXT NOT NULL);
CREATE TABLE datei (
                id INTEGER PRIMARY KEY,
                pruefsumme TEXT NOT NULL UNIQUE,
                titel TEXT,                 -- Dateiname des ERSTEN gesehenen Fundorts (nur Anzeige)
                art TEXT NOT NULL,          -- 'text' | 'binaer'
                volltext_indiziert INTEGER NOT NULL DEFAULT 0,
                groesse INTEGER,
                text TEXT,                  -- Volltext, EINMAL gespeichert
                indiziert TEXT NOT NULL
            );
CREATE TABLE durable_memory(memory_id TEXT PRIMARY KEY,kind TEXT NOT NULL,subject TEXT NOT NULL,value TEXT NOT NULL,source_turn_id TEXT REFERENCES turns(turn_id),user_id TEXT,ts REAL NOT NULL,provenance TEXT NOT NULL);
CREATE TABLE effects(effect_id TEXT PRIMARY KEY,episode_id TEXT REFERENCES workspace_episodes(episode_id),user_id TEXT NOT NULL,capability TEXT NOT NULL,target TEXT NOT NULL,argv TEXT,requested_generation INTEGER NOT NULL,status TEXT NOT NULL,outcome TEXT,ts REAL NOT NULL,verified_at REAL);
CREATE TABLE entityos_arbeitspaket (
  paket_id   TEXT PRIMARY KEY,
  besteller  TEXT NOT NULL,          -- gabriel | andreas, aus dem gepruefsten Zustand
  session_id TEXT NOT NULL,
  auftrag    TEXT NOT NULL,          -- Caveman: was zu tun ist
  womit      TEXT,                   -- die Sache: Datei, Dienst, Tabelle
  warum      TEXT,                   -- die Begruendung, damit ein Mensch pruefen kann
  stand      TEXT NOT NULL,          -- offen | laeuft | fertig | gescheitert | abgelehnt
  ergebnis   TEXT,
  beleg      TEXT,                   -- WOMIT belegt der Ausfuehrer, dass es getan ist
  erstellt   REAL NOT NULL,
  geaendert  REAL NOT NULL
);
CREATE TABLE entityos_artikel_zuordnung(
  artikel_id TEXT PRIMARY KEY,
  gehoert TEXT NOT NULL,           -- gabriel | andreas | gemeinsam | unbekannt
  grund TEXT NOT NULL,
  sicherheit REAL NOT NULL,        -- 0..1
  erfasst REAL NOT NULL
);
CREATE TABLE entityos_erfolge(
  id TEXT PRIMARY KEY,
  art TEXT NOT NULL,               -- erfolg | fehlschlag
  titel TEXT NOT NULL,
  wirkung TEXT,                    -- was es konkret geaendert hat
  beleg TEXT NOT NULL,             -- Messung/Beobachtung. Ohne Beleg kein Eintrag.
  gehoert TEXT,                    -- gabriel | andreas | gemeinsam
  seit_zero INTEGER NOT NULL DEFAULT 0,
  datum TEXT NOT NULL,
  erfasst REAL NOT NULL
);
CREATE TABLE entityos_profil(
  user_id TEXT NOT NULL,
  feld TEXT NOT NULL,
  wert TEXT NOT NULL,
  herkunft TEXT NOT NULL,          -- eigner | iar.frank.ink | abgeleitet | gemessen
  beleg TEXT,
  erfasst REAL NOT NULL,
  PRIMARY KEY(user_id, feld)
);
CREATE TABLE entityos_projekte(
  projekt TEXT PRIMARY KEY,
  gehoert TEXT,                    -- gabriel | andreas | gemeinsam
  gebaut_von TEXT,                 -- kann abweichen: Besitz ist nicht Urheberschaft
  stand TEXT NOT NULL,             -- laufend | abgeschlossen | gescheitert | ruht
  erfolg TEXT,                     -- erfolgreich | nicht_erfolgreich | offen
  seit_zero INTEGER NOT NULL DEFAULT 0,
  beschreibung TEXT,
  beleg TEXT,
  herkunft TEXT NOT NULL,
  erfasst REAL NOT NULL
);
CREATE TABLE entityos_wirte(
  wirt TEXT PRIMARY KEY,
  gehoert_zu TEXT,
  erste_sichtung REAL NOT NULL,
  zuletzt_gesehen REAL NOT NULL,
  generation INTEGER,
  gesund INTEGER NOT NULL DEFAULT 0,
  boot_id TEXT,
  module TEXT NOT NULL DEFAULT '{}',
  quelle TEXT NOT NULL DEFAULT 'herzschlag'
);
CREATE TABLE eos_architekt_quittungen(quittung_id TEXT PRIMARY KEY,ts REAL NOT NULL,hypothese_id TEXT NOT NULL,hypothese_quelle TEXT NOT NULL,hypothese_text TEXT NOT NULL,zweig TEXT,reproduziert INTEGER NOT NULL,befund TEXT,sicherer_rahmen INTEGER,rahmen_grund TEXT,testboden_vorher TEXT,testboden_nachher TEXT,nicht_schlechter INTEGER,nicht_schlechter_grund TEXT,bericht_vorher_hash TEXT,bericht_nachher_hash TEXT,kanarie_status TEXT,urteil TEXT NOT NULL,live_geschaltet INTEGER NOT NULL DEFAULT 0,hinweis TEXT);
CREATE TABLE eos_bewertungen(bewertung_id TEXT PRIMARY KEY,turn_id TEXT NOT NULL,session_id TEXT NOT NULL,user_id TEXT NOT NULL,wert INTEGER NOT NULL CHECK(wert IN (-1,1)),frage_turn_id TEXT,frage_hash TEXT,frage_laenge INTEGER,antwort_hash TEXT NOT NULL,antwort_laenge INTEGER NOT NULL,modell TEXT,ts REAL NOT NULL,UNIQUE(turn_id, user_id));
CREATE TABLE eos_bug_hypothesen(bug_id TEXT PRIMARY KEY,user_id TEXT NOT NULL,ts REAL NOT NULL,beschreibung TEXT NOT NULL,wo TEXT,status TEXT NOT NULL DEFAULT 'OFFEN' CHECK(status IN ('OFFEN','REPRODUZIERT','WIDERLEGT','BEHOBEN')),befund TEXT);
CREATE TABLE fehler (
            id TEXT PRIMARY KEY,
            art TEXT NOT NULL CHECK (art IN ('sql', 'shell', 'python', 'daten', 'provenienz', 'methode')),
            ausloeser_muster TEXT NOT NULL,
            was_passiert TEXT NOT NULL,
            wie_erkannt TEXT NOT NULL,
            wie_vermieden TEXT NOT NULL,
            schwere TEXT NOT NULL CHECK (schwere IN ('hoch', 'mittel', 'niedrig')),
            beleg TEXT NOT NULL,
            quelle TEXT NOT NULL,
            erkannt_am TEXT,
            bestaetigt_durch TEXT
        );
CREATE TABLE folgerung (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            art TEXT NOT NULL CHECK (art IN ('hypothese','implikation','lehre')),
            aussage TEXT NOT NULL,
            begruendung TEXT,
            gilt_fuer TEXT NOT NULL,
            autor TEXT,
            zeit TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'offen' CHECK (status IN ('offen','gestuetzt','widerlegt','abgeloest')),
            widerlegt_durch INTEGER REFERENCES folgerung(id)
        , konfidenz REAL);
CREATE TABLE folgerung_beleg (
            folgerung_id INTEGER NOT NULL REFERENCES folgerung(id),
            beleg_art TEXT NOT NULL CHECK (beleg_art IN
                ('protokoll','artikel','messung','problem','kante','datei')),
            beleg_id TEXT NOT NULL,
            PRIMARY KEY (folgerung_id, beleg_art, beleg_id)
        );
CREATE TABLE fundort (
                datei_id INTEGER NOT NULL,  -- FK auf datei.id (robuster Join)
                pruefsumme TEXT NOT NULL,   -- wie vom Eigentuemer verlangt, zur Anzeige/Direktabfrage
                wirt TEXT NOT NULL,
                pfad TEXT NOT NULL,
                blase TEXT,                 -- NULL = Kern/unbeschraenkt
                geaendert TEXT,
                PRIMARY KEY (wirt, pfad)
            );
CREATE TABLE gedaechtnis_ausbeute(  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL,  turn_id TEXT, rolle TEXT, bahn TEXT, modell TEXT,  genommen INTEGER NOT NULL, verworfen INTEGER NOT NULL, gruende TEXT);
CREATE TABLE grabstein (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        was TEXT NOT NULL,
        ziel_id TEXT NOT NULL,
        autor TEXT,
        zeit TEXT NOT NULL,
        grund TEXT,
        inhalt_hash TEXT NOT NULL
    );
CREATE TABLE graph_edges(edge_id TEXT PRIMARY KEY,src TEXT NOT NULL,dst TEXT NOT NULL,kind TEXT NOT NULL,provenance TEXT NOT NULL);
CREATE TABLE graph_kante(
            source_node_id TEXT NOT NULL,
            target_node_id TEXT NOT NULL,
            edge_type TEXT NOT NULL,
            weight REAL NOT NULL DEFAULT 1.0,
            confidence REAL,
            graph_epoch INTEGER NOT NULL,
            source_kante_art TEXT NOT NULL,
            beleg TEXT,
            built_at TEXT NOT NULL, verfallen INTEGER, protected INTEGER,
            PRIMARY KEY(source_node_id, target_node_id, edge_type)
        ) WITHOUT ROWID;
CREATE TABLE graph_knoten(
            node_id TEXT PRIMARY KEY,
            node_type TEXT NOT NULL,
            external_id TEXT NOT NULL,
            titel TEXT,
            quelle TEXT,
            source_content_hash TEXT,
            datum TEXT,
            metadaten TEXT,
            graph_epoch INTEGER NOT NULL,
            built_at TEXT NOT NULL
        , status TEXT, verfallen INTEGER, protected INTEGER);
CREATE TABLE graph_meta(
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
CREATE TABLE graph_nodes(node_id TEXT PRIMARY KEY,kind TEXT NOT NULL,label TEXT NOT NULL,source_table TEXT NOT NULL,source_id TEXT NOT NULL);
CREATE TABLE gw_absicht(  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL,  turn_id TEXT, session_id TEXT, frage TEXT,  werkzeuge TEXT, aussenwirkung TEXT, angekuendigt TEXT,  verdacht TEXT, grund TEXT);
CREATE TABLE gw_ausstrahlung(  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL,  turn_id TEXT, session_id TEXT, artikel_id TEXT, wert REAL);
CREATE TABLE gw_herkunft(  memory_id TEXT PRIMARY KEY, turn_id TEXT, session_id TEXT, ts REAL NOT NULL,  fremdtext INTEGER NOT NULL DEFAULT 0, werkzeuge TEXT);
CREATE TABLE gw_lernen(  merkmal TEXT NOT NULL, artikel_id TEXT NOT NULL,  boost REAL NOT NULL DEFAULT 0, n INTEGER NOT NULL DEFAULT 0,  belohnt INTEGER NOT NULL DEFAULT 0, ts REAL NOT NULL,  PRIMARY KEY(merkmal, artikel_id));
CREATE TABLE gw_wettbewerb(  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL,  turn_id TEXT, session_id TEXT, artikel_id TEXT, rang INTEGER,  salienz REAL, relevanz REAL, neuheit REAL, wert REAL,  zugelassen INTEGER, gewaehlt INTEGER);
CREATE TABLE heim_belege(beleg_id TEXT PRIMARY KEY, ts REAL NOT NULL, effect_id TEXT, causal_id TEXT,user_id TEXT NOT NULL, wirt TEXT NOT NULL, aktion TEXT NOT NULL,nutzlast_sha256 TEXT NOT NULL, urteil TEXT NOT NULL);
CREATE TABLE kante (
            von TEXT NOT NULL,
            nach TEXT NOT NULL,
            art TEXT NOT NULL,    -- which source field produced this edge
            beleg TEXT, konfidenz REAL, erzeugt_am TEXT, zeitquelle TEXT, verfallen INTEGER DEFAULT 0, protected INTEGER DEFAULT 0,           -- provenance: quelle path of the asserting article
            PRIMARY KEY (von, nach, art)
        );
CREATE TABLE kb_auftrag (
            id               INTEGER PRIMARY KEY AUTOINCREMENT,
            prozess           TEXT NOT NULL,
            nutzlast          TEXT NOT NULL,
            zustand           TEXT NOT NULL DEFAULT 'offen'
                              CHECK (zustand IN ('offen','laeuft','fertig','unbedienbar')),
            versuche          INTEGER NOT NULL DEFAULT 0,
            letzter_grund     TEXT,
            gesperrte_bahnen  TEXT,
            angelegt          TEXT NOT NULL,
            geaendert         TEXT NOT NULL,
            -- unbedienbar OHNE Grund ist verboten: sonst weiss niemand mehr,
            -- warum etwas liegen blieb, und der Auftrag ist faktisch verloren.
            CHECK (zustand <> 'unbedienbar'
                   OR (letzter_grund IS NOT NULL AND TRIM(letzter_grund) <> ''))
        );
CREATE TABLE kb_buchung (
            id                    INTEGER PRIMARY KEY AUTOINCREMENT,
            zeit                   TEXT NOT NULL,
            konto                   TEXT NOT NULL REFERENCES kb_konto(konto),
            zugang                   TEXT NOT NULL REFERENCES kb_zugang(zugang),
            menge                    REAL NOT NULL CHECK (menge >= 0),
            einheit                  TEXT,
            zweck                    TEXT,
            batch_id                 TEXT,
            taetigkeit_id             INTEGER,
            schluessel_hinweis        TEXT,
            quelle                   TEXT NOT NULL DEFAULT 'buchen'
                                     CHECK (quelle IN ('buchen','synthetic')),
            roh_hash                 TEXT UNIQUE
        );
CREATE TABLE kb_verdrahtung (
            prozess         TEXT PRIMARY KEY,
            bahn_erst       TEXT,
            bahn_zweit      TEXT,
            bahn_dritt      TEXT,
            hoechstanteil   REAL NOT NULL
                            CHECK (hoechstanteil > 0.0 AND hoechstanteil <= 1.0),
            begruendung     TEXT NOT NULL CHECK (LENGTH(TRIM(begruendung)) > 0),
            max_je_lauf     INTEGER,
            schema_pflicht  INTEGER,
            angelegt        TEXT NOT NULL
        );
CREATE TABLE kb_warnung (
            id                 INTEGER PRIMARY KEY AUTOINCREMENT,
            zeit                TEXT NOT NULL,
            konto                TEXT,
            zugang                TEXT,
            art                  TEXT NOT NULL CHECK (art IN (
                                 'ueber_norm', 'reset_naehert_sich',
                                 'verbrauch_ohne_fortschritt',
                                 'mehrdeutiger_schluessel',
                                 'kein_limit_kein_muster')),
            text                 TEXT NOT NULL,
            kennzahlen_json       TEXT
        );
CREATE TABLE kommentar (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        artikel_id TEXT NOT NULL,
        text TEXT NOT NULL,
        autor TEXT,
        zeit TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'offen'
            CHECK (status IN ('offen','beantwortet','gestuetzt','widerlegt','unentscheidbar')),
        antwort_folgerung_id INTEGER REFERENCES folgerung(id)
    );
CREATE TABLE kuration (
            artikel_id           TEXT PRIMARY KEY,
            quelle                TEXT,
            ereignis              TEXT,
            klasse                TEXT NOT NULL,
            alt_hash              TEXT,
            neu_hash              TEXT,
            alt_groesse           INTEGER,
            alt_zeilen            INTEGER,
            neu_groesse           INTEGER,
            neu_zeilen            INTEGER,
            erkannt_am            TEXT NOT NULL,
            zuletzt_geprueft_am   TEXT NOT NULL,
            noetig                TEXT NOT NULL,
            status                TEXT NOT NULL DEFAULT 'offen'
        );
CREATE TABLE leases(resource TEXT PRIMARY KEY,holder TEXT NOT NULL,generation INTEGER NOT NULL,expires_at REAL NOT NULL,nonce TEXT NOT NULL);
CREATE TABLE memory_tabelle (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    artikel_id TEXT NOT NULL,
                    memory_text TEXT NOT NULL,
                    quelle TEXT,
                    erstellt_am TEXT NOT NULL DEFAULT (datetime('now')),
                    priority REAL DEFAULT 1.0,
                    tag TEXT
                , user_id TEXT);
CREATE TABLE messung(
            id TEXT PRIMARY KEY,
            bauteil TEXT NOT NULL,
            quelle TEXT NOT NULL,
            zeile_hash TEXT NOT NULL,
            was TEXT NOT NULL,
            wert REAL NOT NULL,
            einheit TEXT NOT NULL,
            zeit TEXT NOT NULL,
            wirt TEXT,
            instanz TEXT,
            roh TEXT NOT NULL
        );
CREATE TABLE messung_meta(
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
CREATE TABLE mv_claude_usage (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    turn_id TEXT,
    session_id TEXT,
    user_id TEXT,
    warm INTEGER NOT NULL DEFAULT 0,
    round_no INTEGER,
    num_turns INTEGER,
    input_tokens INTEGER,
    output_tokens INTEGER,
    cache_read_input_tokens INTEGER,
    cache_creation_input_tokens INTEGER,
    cost_usd REAL,
    duration_ms_claude_code REAL,
    duration_ms_api REAL,
    wall_ms REAL,
    created_at REAL NOT NULL
);
CREATE TABLE mv_eval_runs (
    run_id TEXT PRIMARY KEY,
    iteration INTEGER NOT NULL,
    prompt_version TEXT NOT NULL,
    eval_set_size INTEGER NOT NULL,
    pass_rate REAL NOT NULL,
    avg_faithfulness REAL NOT NULL,
    avg_readability REAL NOT NULL,
    fabrication_count INTEGER NOT NULL,
    notes TEXT,
    created_at REAL NOT NULL
);
CREATE TABLE mv_prestage_state (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL UNIQUE,
    value_json TEXT NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE mv_prestage_turns (
    prestage_id TEXT PRIMARY KEY,
    turn_id TEXT,
    session_id TEXT,
    user_id TEXT,
    raw_prompt TEXT NOT NULL,
    world_digest TEXT,
    connected_systems_json TEXT,
    caveman_prompt TEXT NOT NULL,
    tool_selection_json TEXT,
    memory_artefacts_json TEXT,
    outsourced_json TEXT,
    user_intent TEXT,
    watch_out TEXT,
    hypotheses_json TEXT,
    counter_hypotheses_json TEXT,
    prestage_model TEXT,
    prestage_receipt_json TEXT,
    created_at REAL NOT NULL
, epistemik_json TEXT, epistemik_bekannt_n INTEGER, epistemik_unbekannt_n INTEGER, routing_key TEXT, self_adapted INTEGER, translation_raw_fallback INTEGER, self_reported_gap INTEGER, self_reported_gap_marker TEXT, outcome_ok INTEGER, korpus_treffer_n INTEGER, effects_evidence_json TEXT);
CREATE TABLE mv_translation_log (
    translation_id TEXT PRIMARY KEY,
    turn_id TEXT,
    prestage_id TEXT,
    caveman_original TEXT NOT NULL,
    german_translation TEXT NOT NULL,
    translator_model TEXT,
    translator_receipt_json TEXT,
    faithfulness_score REAL,
    readability_score REAL,
    judge_model TEXT,
    judge_verdict_json TEXT,
    fabrication_flag INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);
CREATE TABLE mv_uebersetzung_ausfall(  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL,  turn_id TEXT, session_id TEXT, fehler TEXT);
CREATE TABLE om_hypothese_implikation(
    id INTEGER PRIMARY KEY,
    artikel_id TEXT NOT NULL,
    hypothese_id TEXT,
    hypothese_text TEXT NOT NULL,
    text TEXT NOT NULL,
    konfidenz REAL NOT NULL,
    modell TEXT NOT NULL,
    erzeugt_am TEXT NOT NULL
);
CREATE TABLE om_lauf(
    id INTEGER PRIMARY KEY,
    zeit TEXT NOT NULL,
    schritt TEXT NOT NULL,
    ok INTEGER NOT NULL,
    anzahl INTEGER NOT NULL DEFAULT 0,
    ms INTEGER NOT NULL DEFAULT 0,
    hinweis TEXT
);
CREATE TABLE om_projekt(
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    art TEXT NOT NULL,              -- 'feld' (aus artikel.projekt) | 'cluster' (Ko-Vorkommen/Graph)
    eltern_id TEXT,                 -- NULL = keine Elternbeziehung belegt
    konfidenz REAL NOT NULL,
    begruendung TEXT NOT NULL,
    anzahl_artikel INTEGER NOT NULL DEFAULT 0,
    aktualisiert_am TEXT NOT NULL
);
CREATE TABLE om_projekt_kante(
    a_id TEXT NOT NULL,
    b_id TEXT NOT NULL,
    staerke REAL NOT NULL,
    beleg TEXT NOT NULL,
    aktualisiert_am TEXT NOT NULL,
    PRIMARY KEY(a_id, b_id)
);
CREATE TABLE om_projekt_mitglied(
    artikel_id TEXT NOT NULL,
    projekt_id TEXT NOT NULL,
    konfidenz REAL NOT NULL,
    PRIMARY KEY(artikel_id, projekt_id)
);
CREATE TABLE om_skizze(
    artikel_id TEXT PRIMARY KEY,
    mermaid TEXT NOT NULL,
    quelle TEXT NOT NULL,           -- 'mechanisch:<feld>' oder 'modell:<name>'
    erzeugt_am TEXT NOT NULL
);
CREATE TABLE om_zusammenfassung(
    artikel_id TEXT PRIMARY KEY,
    text TEXT NOT NULL,
    modell TEXT NOT NULL,
    erzeugt_am TEXT NOT NULL
);
CREATE TABLE problem (
            id TEXT PRIMARY KEY,
            bauteil TEXT,
            quelle TEXT NOT NULL,
            zeile_hash TEXT NOT NULL,
            text TEXT NOT NULL,
            art TEXT NOT NULL CHECK (art IN ('problem','huerde','risiko','offene_frage')),
            erkannt_am TEXT,
            status TEXT NOT NULL DEFAULT 'offen' CHECK (status IN ('offen','geloest')),
            geloest_am TEXT,
            geloest_durch TEXT
        );
CREATE TABLE pu_lage (
        schluessel TEXT PRIMARY KEY, wert TEXT NOT NULL, zeit TEXT NOT NULL
    );
CREATE TABLE pu_takt (
        folge INTEGER PRIMARY KEY,
        clay_id TEXT NOT NULL,
        zeit TEXT NOT NULL,
        monoton REAL NOT NULL,
        boot_id TEXT NOT NULL,
        art TEXT NOT NULL,
        delta INTEGER NOT NULL DEFAULT 0,
        kosten_us REAL,
        modellaufrufe INTEGER NOT NULL DEFAULT 0,
        werkzeugaufrufe INTEGER NOT NULL DEFAULT 0,
        detail TEXT
    );
CREATE TABLE retrieval_entrypoint_policy(entry_key TEXT PRIMARY KEY,capital REAL NOT NULL DEFAULT 0.0,reward_ema REAL NOT NULL DEFAULT 0.0,pulls INTEGER NOT NULL DEFAULT 0,updated_at REAL NOT NULL);
CREATE TABLE retrieval_episodes(retrieval_id TEXT PRIMARY KEY,turn_id TEXT NOT NULL UNIQUE REFERENCES turns(turn_id),episode_id TEXT NOT NULL UNIQUE REFERENCES workspace_episodes(episode_id),causal_id TEXT NOT NULL UNIQUE,session_id TEXT NOT NULL REFERENCES sessions(session_id),user_id TEXT NOT NULL REFERENCES users(user_id),generation INTEGER NOT NULL,policy_version INTEGER NOT NULL,mode TEXT NOT NULL CHECK(mode IN ('SHADOW','ACTIVE')),query_hash TEXT NOT NULL,query_token_hashes TEXT NOT NULL,selected_memory_ids TEXT NOT NULL,shadow_memory_ids TEXT NOT NULL,entry_keys TEXT NOT NULL,budget_chars INTEGER NOT NULL,chars_selected INTEGER NOT NULL,status TEXT NOT NULL CHECK(status IN ('PRESENT','UNKNOWN')),ts REAL NOT NULL);
CREATE TABLE retrieval_feedback(receipt_id TEXT PRIMARY KEY,retrieval_id TEXT NOT NULL REFERENCES retrieval_episodes(retrieval_id) ON DELETE CASCADE,causal_id TEXT NOT NULL,generation INTEGER NOT NULL,credit REAL NOT NULL,signal_class TEXT NOT NULL,ts REAL NOT NULL);
CREATE TABLE retrieval_policy_state(singleton INTEGER PRIMARY KEY CHECK(singleton=1),mode TEXT NOT NULL CHECK(mode IN ('SHADOW','ACTIVE')),policy_version INTEGER NOT NULL,updated_at REAL NOT NULL);
CREATE TABLE schluessel_lage (
        schluessel      TEXT PRIMARY KEY,
        zuletzt_geprueft TEXT,
        http            INTEGER,
        ms              REAL,
        einordnung      TEXT,      -- MECHANISCH, nur hier steht die Wahrheit
        seit            TEXT,      -- wann dieser Zustand begann
        fehlertext      TEXT,
        modell_meinung  TEXT,      -- VORSCHLAG eines Modells, keine Tatsache
        geprueft_gesamt INTEGER DEFAULT 0,
        gesund_gesamt   INTEGER DEFAULT 0
    , sonde TEXT, rest_kontingent TEXT);
CREATE TABLE schluessel_lauf (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        zeit TEXT NOT NULL, schluessel TEXT NOT NULL,
        http INTEGER, ms REAL, einordnung TEXT, fehlertext TEXT
    , sonde TEXT, rest_kontingent TEXT);
CREATE TABLE sessions(session_id TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(user_id),created_at REAL NOT NULL,updated_at REAL NOT NULL,generation INTEGER NOT NULL DEFAULT 1,terminal_name TEXT NOT NULL UNIQUE);
CREATE TABLE sicht_arbeitsraum (
  eintrag_id    TEXT PRIMARY KEY,
  aufnahme_id   TEXT NOT NULL,
  kandidat_id   TEXT NOT NULL,
  objekt_id     TEXT,
  hypothese_id  TEXT,
  turn_id       TEXT,
  session_id    TEXT,
  angemeldet_am REAL NOT NULL,
  -- Die Zuendmerkmale aus der Architektur, Abschnitt „G": Neuheit,
  -- Vorhersagefehler, Ungewissheit, Zielbezug, Risiko.
  zuendungsgrund TEXT NOT NULL DEFAULT '{}',
  zuendung      INTEGER NOT NULL DEFAULT 0,
  broadcast_id  TEXT,
  abgelehnt_grund TEXT,
  entschieden_am REAL
);
CREATE TABLE sicht_aufnahme (
  aufnahme_id   TEXT PRIMARY KEY,
  datei_id      TEXT,
  quelle_id     TEXT NOT NULL,
  quelle_klasse TEXT NOT NULL,
  bild_hash     TEXT,
  breite        INTEGER,
  hoehe         INTEGER,
  user_id       TEXT,
  turn_id       TEXT,
  causal_id     TEXT,
  session_id    TEXT,
  stufe         TEXT NOT NULL,
  stufe_version TEXT,
  -- ⭐ Das ist die Rueckwaertsrichtung des Abrufs: was der Bestand VOR der
  -- Analyse schon wusste und was deshalb in den Messauftrag ging. Ohne diese
  -- Spalte laesst sich spaeter nicht mehr sagen, ob eine Erkennung aus dem
  -- Bild kam oder aus der Erwartung (NR-RET-014, Prior-Dominanz).
  abruf_kontext TEXT,
  abruf_treffer INTEGER DEFAULT 0,
  dauer_ms      REAL,
  ergebnis      TEXT,
  fehlergrund   TEXT,
  begonnen_am   REAL NOT NULL,
  beendet_am    REAL
);
CREATE TABLE sicht_evidenz (
  evidenz_id        TEXT PRIMARY KEY,
  aufnahme_id       TEXT NOT NULL,
  quelle_id         TEXT NOT NULL,
  quelle_epoche     INTEGER NOT NULL,
  aufnahme_zeit     REAL,
  eingang_zeit      REAL NOT NULL,
  -- Nicht die Bildpunkte, nur ihr Fingerabdruck. Das Bild bleibt in der
  -- Dateiablage; eine Datenbank ist der falsche Ort fuer Bilddaten, und ein
  -- Hash reicht, um spaeter zu beweisen, dass es dasselbe Bild war.
  rohbezug_hash     TEXT,
  raum_bezug        TEXT,
  transformation    TEXT NOT NULL,
  transformation_version TEXT NOT NULL,
  beobachtungsart   TEXT NOT NULL,
  wert              TEXT NOT NULL,
  bottom_up_praezision REAL,
  -- ⚠️ NR-RET-012: YOLO-Konfidenz, CLIP-Kosinus und OCR-Guete sind NICHT
  -- vergleichbar. Diese Spalte sagt, gegen welche Kalibrierung die Zahl
  -- gelesen werden darf. Steht hier 'UNKALIBRIERT', ist die Zahl nur
  -- innerhalb derselben Transformation ordnend, nicht ueber sie hinweg.
  kalibrierung_ref  TEXT NOT NULL DEFAULT 'UNKALIBRIERT',
  -- Konstant. Eine Spalte, die immer dasselbe sagt, ist hier Absicht: sie
  -- steht in jeder Zeile, die jemand liest.
  autoritaet        TEXT NOT NULL DEFAULT 'NUR_BEOBACHTUNG',
  erzeugt_am        REAL NOT NULL
);
CREATE TABLE sicht_hypothese (
  hypothese_id  TEXT PRIMARY KEY,
  aufnahme_id   TEXT NOT NULL,
  anker         TEXT NOT NULL,
  art           TEXT NOT NULL,
  -- ⭐⭐ F57, mechanisch: mengenwertige Lesarten
  -- [{"lesart":..., "p":..., "aus":[evidenz_id,...]}, ...].
  -- Eine Kaskadenstufe darf die Gewichte verschieben, aber keine Lesart
  -- entfernen — siehe verengen(). In einer vierstufigen Kaskade ist ein
  -- frueher Ausschluss an vier Stellen nicht mehr einholbar.
  lesarten      TEXT NOT NULL,
  lesarten_geschlossen INTEGER NOT NULL DEFAULT 0,
  stuetzende_evidenz    TEXT NOT NULL DEFAULT '[]',
  widersprechende_evidenz TEXT NOT NULL DEFAULT '[]',
  bestand_stuetze       TEXT NOT NULL DEFAULT '[]',
  sensor_praezision     REAL,
  prior_praezision      REAL,
  kontext_verstaerkung  REAL,
  -- Anteil der Stuetzung, der aus dem Bestand statt aus dem Bild kommt.
  -- NR-RET-014: ein starker Prior kann schwache Sensorik dominieren und die
  -- Trefferquote heben, waehrend er falsche Vorannahmen mit durchwinkt.
  -- Deshalb als Zahl gefuehrt und nicht als Gefuehl.
  prior_dominanz        REAL,
  zuversicht    REAL,
  zustand       TEXT NOT NULL,
  revision      INTEGER NOT NULL DEFAULT 1,
  vorgaenger_id TEXT,
  abgeloest_von TEXT,
  erzeugt_am    REAL NOT NULL
);
CREATE TABLE sicht_kaskade_stufe (
  stufe         TEXT PRIMARY KEY,
  rang          INTEGER NOT NULL,
  zweck         TEXT NOT NULL,
  fehlerfall    TEXT NOT NULL,
  aktiv         INTEGER NOT NULL DEFAULT 0,
  gemessen_ms   REAL,
  messgrundlage TEXT NOT NULL,
  quelle        TEXT
);
CREATE TABLE sicht_merkmal (
  merkmal_id   TEXT PRIMARY KEY,
  aufnahme_id  TEXT NOT NULL,
  anker        TEXT NOT NULL,
  verfahren    TEXT NOT NULL,
  dimension    INTEGER NOT NULL,
  vektor       TEXT NOT NULL,
  rahmen_hash  TEXT,
  erzeugt_am   REAL NOT NULL
);
CREATE TABLE sicht_nutzung (
  nutzung_id    TEXT PRIMARY KEY,
  eintrag_id    TEXT,
  objekt_id     TEXT,
  evidenz_id    TEXT,
  turn_id       TEXT,
  causal_id     TEXT,
  nutzungsart   TEXT NOT NULL,
  beleg         TEXT,
  -- ⭐ Wer das festgestellt hat. „MECHANISCH" heisst: eine Regel hat es
  -- geprueft. Ein Modell, das behauptet, es habe etwas benutzt, ist kein
  -- Beleg — genau davor warnt NR-RET-017.
  festgestellt_von TEXT NOT NULL,
  erzeugt_am    REAL NOT NULL
);
CREATE TABLE sicht_sichtbarkeit (
  sichtbarkeit  TEXT PRIMARY KEY,
  vorlage_en    TEXT NOT NULL,
  messbar       INTEGER NOT NULL,
  belegt_abwesenheit INTEGER NOT NULL,
  zerfall       TEXT NOT NULL,
  warum         TEXT NOT NULL
);
CREATE TABLE sicht_weltobjekt (
  objekt_id     TEXT PRIMARY KEY,
  quelle_id     TEXT NOT NULL,
  semantische_identitaet TEXT,
  erst_aufnahme_id TEXT NOT NULL,
  erst_gesehen_am  REAL NOT NULL,
  vorgaenger_id TEXT,
  teilung_von   TEXT,
  verschmelzung_von TEXT,
  provenienz    TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE sicht_weltobjekt_stand (
  stand_id      TEXT PRIMARY KEY,
  objekt_id     TEXT NOT NULL,
  gueltig_ab    REAL NOT NULL,
  gueltig_bis   REAL,
  sichtbarkeit  TEXT NOT NULL,
  -- Nicht schmueckend: der Grund unterscheidet „VERDECKT, weil eine Kiste
  -- davor steht" von „VERDECKT, weil wir es annehmen". Ohne Grund ist ein
  -- Sichtbarkeitszustand eine Behauptung.
  sichtbarkeit_grund TEXT,
  raum_zustand  TEXT,
  merkmale_mit_evidenz TEXT NOT NULL DEFAULT '[]',
  beziehungen_mit_evidenz TEXT NOT NULL DEFAULT '[]',
  letzte_positive_evidenz_epoche INTEGER,
  letzte_explizit_negative_epoche INTEGER,
  ungewissheit  REAL,
  stuetzende_hypothese_id TEXT,
  aufnahme_id   TEXT,
  turn_id       TEXT,
  causal_id     TEXT,
  erzeugt_am    REAL NOT NULL
);
CREATE TABLE sicht_zuordnung (
  zuordnung_id  TEXT PRIMARY KEY,
  aufnahme_id   TEXT NOT NULL,
  anker         TEXT NOT NULL,
  objekt_id     TEXT,
  entscheidung  TEXT NOT NULL,
  begruendung   TEXT NOT NULL,
  aehnlichkeit  REAL,
  abstand_zum_zweiten REAL,
  verfahren     TEXT NOT NULL,
  verfahren_version TEXT,
  erzeugt_am    REAL NOT NULL
);
CREATE TABLE speicher_rueckweg(pfad TEXT PRIMARY KEY, erfasst REAL NOT NULL, warum TEXT, modelle INTEGER, verzeichnis TEXT NOT NULL);
CREATE TABLE speicherwacht_log(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, belegt_prozent REAL, frei_gb REAL, stufe TEXT, gehandelt INTEGER NOT NULL, befreit_gb REAL, bericht TEXT, df_gb REAL, gezaehlt_gb REAL, luecke_gb REAL, nicht_zaehlbar TEXT, bilanz_urteil TEXT);
CREATE TABLE taetigkeit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    wirt TEXT,
    instanz TEXT,
    sitzung TEXT,
    zeit TEXT,
    werkzeug TEXT,
    ziel_pfad TEXT,
    aktion TEXT,
    ergebnis TEXT,
    quelle TEXT,
    zeile_nr INTEGER,
    roh_hash TEXT UNIQUE
);
CREATE TABLE taetigkeit_kante (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    taetigkeit_id INTEGER NOT NULL,
    artikel_id TEXT NOT NULL,
    art TEXT NOT NULL,
    beleg TEXT,
    UNIQUE(taetigkeit_id, artikel_id, art)
);
CREATE TABLE turn_compressions(
    compression_id TEXT PRIMARY KEY,
    turn_id TEXT NOT NULL REFERENCES turns(turn_id),
    session_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    level INTEGER NOT NULL,
    level_name TEXT NOT NULL,
    content TEXT NOT NULL,
    source_sha256 TEXT NOT NULL,
    derived_from_turn_ids TEXT NOT NULL,
    extractor TEXT NOT NULL,
    prompt_version TEXT,
    created_at REAL NOT NULL,
    UNIQUE(turn_id, level)
);
CREATE TABLE turns(turn_id TEXT PRIMARY KEY,session_id TEXT NOT NULL REFERENCES sessions(session_id),user_id TEXT NOT NULL REFERENCES users(user_id),ordinal INTEGER NOT NULL,ts REAL NOT NULL,role TEXT NOT NULL CHECK(role IN ('user','assistant','system','tool')),content TEXT NOT NULL,fidelity TEXT NOT NULL DEFAULT 'full',compression_generation INTEGER NOT NULL DEFAULT 0,resource_refs TEXT NOT NULL DEFAULT '[]',causal_refs TEXT NOT NULL DEFAULT '[]',provenance TEXT NOT NULL DEFAULT '{}',UNIQUE(session_id, ordinal));
CREATE TABLE users(user_id TEXT PRIMARY KEY,display_name TEXT NOT NULL,rights TEXT NOT NULL DEFAULT 'equal',clerk_subject TEXT UNIQUE);
CREATE TABLE vd_aufnahme (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        zeit          TEXT NOT NULL,
        strom         TEXT NOT NULL,
        neu           INTEGER NOT NULL,
        geaendert     INTEGER NOT NULL,
        offen_gesamt  INTEGER NOT NULL,
        schwelle      INTEGER NOT NULL,
        ausgeloest    INTEGER NOT NULL
    );
CREATE TABLE vd_gesehen (
        strom            TEXT NOT NULL,
        quell_id         TEXT NOT NULL,
        zeit             TEXT NOT NULL,
        anreicherung_id  INTEGER,
        PRIMARY KEY (strom, quell_id)
    );
CREATE TABLE vd_grenze (
        zugang            TEXT PRIMARY KEY,
        anzahl_429        INTEGER NOT NULL DEFAULT 0,
        erste_429         TEXT,
        letzte_429        TEXT,
        letzte_wartezeit  REAL,
        rufe_ohne_429     INTEGER NOT NULL DEFAULT 0,
        bemerkung         TEXT
    );
CREATE TABLE vd_lauf (
        id               INTEGER PRIMARY KEY AUTOINCREMENT,
        zeit             TEXT NOT NULL,
        strom            TEXT NOT NULL,
        quellen          INTEGER NOT NULL,
        bahn             TEXT,
        modell           TEXT,
        http             INTEGER,
        dauer_ms         REAL,
        token_ein        INTEGER,
        token_aus        INTEGER,
        ergebnis         TEXT NOT NULL,
        grund            TEXT,
        detail           TEXT,
        anreicherung_id  INTEGER,
        verdichtung_id   TEXT
    );
CREATE TABLE vd_strom (
        strom            TEXT PRIMARY KEY,
        schwelle         INTEGER NOT NULL,
        rate_je_stunde   REAL,
        rate_beleg       TEXT,
        aktiv            INTEGER NOT NULL DEFAULT 1,
        angelegt         TEXT NOT NULL,
        letzte_pruefung  TEXT,
        letzter_lauf     TEXT
    , portion INTEGER);
CREATE TABLE vp_alias (
      alias_id INTEGER PRIMARY KEY AUTOINCREMENT,
      target_kind TEXT, target_id TEXT, alias_norm TEXT,
      alias_class TEXT, confidence REAL, source_epoch INTEGER
    );
CREATE TABLE vp_alias_df (
  wort TEXT PRIMARY KEY,
  df INTEGER NOT NULL,          -- in wie vielen Aliassen kommt das Wort vor
  gebaut_am TEXT
);
CREATE TABLE vp_alias_meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE vp_edge_lern (
      query_class TEXT, edge_art TEXT,
      gewicht REAL DEFAULT 0, beobachtungen INTEGER DEFAULT 0,
      zuletzt_gelernt TEXT, gesehen INTEGER DEFAULT 0, genutzt INTEGER DEFAULT 0,
      PRIMARY KEY(query_class, edge_art)
    );
CREATE TABLE vp_edge_lern_backup_preflift(
  query_class TEXT,
  edge_art TEXT,
  gewicht REAL,
  beobachtungen INT,
  zuletzt_gelernt TEXT
);
CREATE TABLE vp_ereignis (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      zeit TEXT, art TEXT, detail TEXT
    );
CREATE TABLE vp_erfolgsmarke (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts REAL NOT NULL, frage TEXT, region TEXT, anker TEXT,
  getragen INTEGER,              -- 1 = der Eintritt hat zur Antwort gefuehrt
  quelle TEXT                    -- wer die Marke gesetzt hat
);
CREATE TABLE vp_gesehen (
      lauf TEXT, record_id TEXT, zeit TEXT
    );
CREATE TABLE vp_karte_region (
  version INTEGER NOT NULL, region TEXT NOT NULL,
  projekt TEXT, art TEXT, artikel_n INTEGER,
  landmarken TEXT,               -- JSON: die am staerksten vernetzten Artikel
  PRIMARY KEY(version, region)
);
CREATE TABLE vp_karte_version (
  version INTEGER PRIMARY KEY AUTOINCREMENT,
  gebaut_am TEXT NOT NULL,
  anlass TEXT,
  regionen INTEGER, landmarken INTEGER, wegweiser INTEGER,
  korpus_artikel INTEGER, korpus_kanten INTEGER,
  verhaeltnis REAL,              -- Kartenzeilen / Korpuszeilen. Muss klein bleiben.
  erkundungsanteil REAL DEFAULT 0.0,   -- 0.0 = Gegenmittel gegen das Echo NICHT aktiv
  dauer_s REAL
);
CREATE TABLE vp_karte_wegweiser (
  version INTEGER NOT NULL, wort TEXT NOT NULL, region TEXT NOT NULL,
  staerke REAL NOT NULL,         -- Lift: wie stark zeigt dieses Wort auf die Region
  PRIMARY KEY(version, wort, region)
);
CREATE TABLE vp_lese_log (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      zeit TEXT, ort_id TEXT, paket_id TEXT, bytes INTEGER, erlaubt INTEGER, grund TEXT
    );
CREATE TABLE vp_paket_log (
      paket_id TEXT PRIMARY KEY, zeit TEXT, epoch_sekunden INTEGER,
      frage TEXT, orte_json TEXT
    );
CREATE TABLE vp_plan_cache (
      sig_hash TEXT PRIMARY KEY,
      source_epoch INTEGER, graph_epoch INTEGER,
      anchor_ids TEXT, gap_terms TEXT,
      plan_json TEXT,
      erzeugt_am TEXT, treffer_anzahl INTEGER DEFAULT 0, zuletzt_getroffen TEXT
    );
CREATE TABLE vp_sitzung (
      id TEXT PRIMARY KEY,
      rechner TEXT NOT NULL,
      rolle TEXT NOT NULL,           -- z.B. 'clayverse' / 'gabriel' / 'andreas'
      gestartet REAL NOT NULL,
      lebenszeichen REAL NOT NULL
    );
CREATE TABLE vp_snapshot (
      snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
      erzeugt_am TEXT, state_hash TEXT,
      normals_score TEXT, normals_bestanden INTEGER,
      beobachtungen_gesamt INTEGER, edge_lern_snapshot TEXT
    , source_epoch INTEGER, graph_epoch INTEGER);
CREATE TABLE vp_weg (
  von TEXT NOT NULL,
  nach TEXT NOT NULL,
  art TEXT,                          -- Kantenart, aus der der Weg entstand
  nutzung INTEGER NOT NULL DEFAULT 0,
  getragen INTEGER NOT NULL DEFAULT 0,
  guete REAL NOT NULL DEFAULT 0.0,   -- 0 = langsame Strasse, 1 = Autobahn
  sitzungen TEXT,                    -- verschiedene Sitzungen, die ihn trugen (JSON-Liste)
  tunnel INTEGER NOT NULL DEFAULT 0,
  erste_nutzung REAL NOT NULL,
  letzte_nutzung REAL NOT NULL,
  PRIMARY KEY(von, nach)
);
CREATE TABLE wa_ereignis (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        zeit TEXT, art TEXT, ziel TEXT, detail TEXT, quelle TEXT
    );
CREATE TABLE wa_grenze (
        id INTEGER PRIMARY KEY AUTOINCREMENT, zeit TEXT, detail TEXT
    );
CREATE TABLE wa_snapshot (
        ziel TEXT PRIMARY KEY,
        zeit TEXT, rchar INTEGER, wchar INTEGER, cpu_ticks INTEGER,
        active_enter TEXT, active_state TEXT
    );
CREATE TABLE wake_events(
    coalesce_key TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    subject_ref TEXT,
    ts REAL NOT NULL,
    first_ts REAL NOT NULL,
    count INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE weg(
            id TEXT PRIMARY KEY,
            ursprung TEXT NOT NULL,
            ziel_wirt TEXT NOT NULL,
            ziel_dienst TEXT,
            ziel_pfad TEXT,
            transport TEXT NOT NULL,
            proxyjump_via TEXT,
            konto TEXT,
            befehl TEXT NOT NULL,
            tor TEXT NOT NULL,
            darf TEXT NOT NULL,
            schritte TEXT,
            erreichbar INTEGER NOT NULL,
            fehler TEXT,
            zuletzt_bewiesen TEXT NOT NULL,
            beleg TEXT NOT NULL
        );
CREATE TABLE wk_aufgabe (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        art           TEXT NOT NULL,
        artikel_id    TEXT NOT NULL,
        wert          REAL NOT NULL DEFAULT 0,
        zustand       TEXT NOT NULL DEFAULT 'offen'
                      CHECK (zustand IN ('offen','laeuft','fertig','verworfen','unbedienbar')),
        versuche      INTEGER NOT NULL DEFAULT 0,
        letzter_grund TEXT,
        angelegt      TEXT NOT NULL,
        geaendert     TEXT NOT NULL,
        UNIQUE (art, artikel_id)
    );
CREATE TABLE wm_cast_regel (
        von_domaene  TEXT NOT NULL,
        nach_domaene TEXT NOT NULL,
        erlaubt      INTEGER NOT NULL,
        bedingung    TEXT,
        beleg        TEXT NOT NULL,
        kandidat     TEXT NOT NULL,
        offen        INTEGER NOT NULL DEFAULT 1,
        erzeugt_am   TEXT NOT NULL,
        PRIMARY KEY (von_domaene, nach_domaene)
    );
CREATE TABLE wm_guss_log (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        zeit         TEXT NOT NULL,
        von_domaene  TEXT NOT NULL,
        nach_domaene TEXT NOT NULL,
        ergebnis     TEXT NOT NULL,
        grund        TEXT NOT NULL,
        bedingung    TEXT,
        beleg        TEXT,
        gegenstand   TEXT,
        kandidat     TEXT NOT NULL,
        offen        INTEGER NOT NULL DEFAULT 1
    );
CREATE TABLE wm_lesart (
        lesart_id    TEXT PRIMARY KEY,
        artikel_id   TEXT NOT NULL,
        achse        TEXT NOT NULL,
        wert         TEXT,
        kontext_json TEXT NOT NULL DEFAULT '{}',
        domaene      TEXT NOT NULL DEFAULT 'FACT_EXACT',
        basis_json   TEXT NOT NULL,
        quelle       TEXT NOT NULL,
        konfidenz    REAL,
        erzeugt_am   TEXT NOT NULL,
        gueltig_von  TEXT NOT NULL,
        gueltig_bis  TEXT,
        kandidat     TEXT NOT NULL,
        offen        INTEGER NOT NULL DEFAULT 1,
        offen_grund  TEXT
    );
CREATE TABLE wm_topologie (
        von          TEXT NOT NULL,
        nach         TEXT NOT NULL,
        topologie    TEXT NOT NULL,
        herkunft_art TEXT NOT NULL DEFAULT '',
        gewicht      REAL NOT NULL DEFAULT 1.0,
        basis_json   TEXT NOT NULL,
        quelle       TEXT,
        erzeugt_am   TEXT NOT NULL,
        gueltig_von  TEXT NOT NULL,
        gueltig_bis  TEXT,
        kandidat     TEXT NOT NULL,
        offen        INTEGER NOT NULL DEFAULT 1,
        offen_grund  TEXT,
        PRIMARY KEY (von, nach, topologie, herkunft_art)
    );
CREATE TABLE wm_topologie_name (
        topologie  TEXT PRIMARY KEY,
        h_nummer   TEXT NOT NULL,
        bedeutung  TEXT NOT NULL,
        kandidat   TEXT NOT NULL,
        offen      INTEGER NOT NULL DEFAULT 1
    );
CREATE TABLE workspace_episodes(episode_id TEXT PRIMARY KEY,session_id TEXT NOT NULL REFERENCES sessions(session_id),ts REAL NOT NULL,observation_turn_id TEXT REFERENCES turns(turn_id),salience REAL NOT NULL,alternatives TEXT NOT NULL,selected TEXT,state TEXT NOT NULL);
CREATE TABLE zero_raum (
  session_id TEXT PRIMARY KEY,          -- eine Zeile je Sitzung, wird ueberschrieben
  mensch     TEXT NOT NULL,             -- gabriel | andreas
  platz      INTEGER NOT NULL,
  was        TEXT NOT NULL,             -- Caveman: was ich gerade tue
  womit      TEXT,                      -- die angefasste Sache: Datei, Tabelle, Dienst
  zustand    TEXT NOT NULL,             -- arbeitet | wartet | frei
  seit       REAL NOT NULL,
  spitzname  TEXT                       -- PHASE 37, stern.py-Selbstheilung migriert dies auch nachtraeglich
);
CREATE TABLE zero_raum_ruf (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts REAL NOT NULL,
  von TEXT NOT NULL,
  text TEXT NOT NULL
);
CREATE TABLE star_abruf_gezeigt(session_id TEXT NOT NULL, item_id TEXT NOT NULL, ts REAL NOT NULL, PRIMARY KEY(session_id, item_id));
CREATE TABLE star_konfig(
  schluessel TEXT PRIMARY KEY,
  wert TEXT NOT NULL,
  typ TEXT NOT NULL,
  quelle TEXT,
  geaendert REAL NOT NULL
);
CREATE TABLE star_digest(
  "commit" TEXT PRIMARY KEY,
  datum TEXT,
  titel TEXT,
  geholt_am REAL,
  lauf_id TEXT
);
CREATE TABLE star_digest_lauf(
  lauf_id TEXT PRIMARY KEY,
  generated_at TEXT,
  dauer_ms INTEGER,
  quelle TEXT,
  lookback_tage INTEGER,
  fehler TEXT,
  unveraendert INTEGER
);
CREATE TABLE star_faehigkeit(tool_name TEXT PRIMARY KEY, zugelassen INTEGER NOT NULL DEFAULT 1, grund TEXT, geaendert REAL NOT NULL);
CREATE TABLE udb_nvidia_embedding (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    artikel_id TEXT NOT NULL,
    quelle_tabelle TEXT NOT NULL DEFAULT 'artikel' CHECK (quelle_tabelle IN ('artikel','durable_memory')),
    modell TEXT NOT NULL,
    dim INTEGER NOT NULL,
    embedding_json TEXT NOT NULL,
    erstellt_am TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(artikel_id, quelle_tabelle)
);
CREATE TABLE retrieval_episodes_semantisch (
    retrieval_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    generation INTEGER NOT NULL,
    modell TEXT NOT NULL,
    query_hash TEXT NOT NULL,
    kandidaten_anzahl INTEGER NOT NULL,
    ausgewaehlt_json TEXT NOT NULL,
    mechanisch_selected_json TEXT,
    weicht_ab INTEGER NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('PRESENT','UNKNOWN','FEHLER')),
    ts REAL NOT NULL
);
CREATE TABLE bau_historie (
  eintrag_id   TEXT PRIMARY KEY,
  phase        TEXT NOT NULL,
  beschreibung TEXT,
  abgeschlossen_am TEXT NOT NULL,
  von          TEXT NOT NULL,
  messergebnis TEXT,
  beleg        TEXT,
  erzeugt_am   TEXT NOT NULL
);
CREATE TABLE gw_dauersieger(artikel_id TEXT PRIMARY KEY, serie INTEGER NOT NULL DEFAULT 0, zuletzt_ts REAL NOT NULL, zuletzt_session TEXT);
CREATE TABLE star_sebukku(session_id TEXT PRIMARY KEY, ts REAL, grund TEXT, effect_id TEXT);
CREATE TABLE system_gesundheit(id TEXT PRIMARY KEY, ts REAL, cpu_prozent REAL, ram_prozent REAL, disk_prozent REAL, load1 REAL, load5 REAL, load15 REAL, kerne INTEGER, quelle TEXT, roh TEXT);
CREATE TABLE system_bestand(id TEXT PRIMARY KEY, lauf_id TEXT, ts REAL, kategorie TEXT, name TEXT, version TEXT, quelle TEXT);
CREATE TABLE themen_status(thema_key TEXT PRIMARY KEY, thema TEXT NOT NULL, status_text TEXT NOT NULL, stand TEXT NOT NULL, paket_id TEXT, session_id TEXT, aktualisiert REAL NOT NULL);
CREATE TABLE voice_approvals(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, action_id TEXT NOT NULL, event TEXT NOT NULL, kind TEXT, action_text TEXT, risk TEXT, decision TEXT, reason TEXT, heard TEXT, latency_s REAL, owner TEXT);
CREATE TABLE perc_memory(memory_id TEXT PRIMARY KEY, ts REAL NOT NULL, frame_sha256 TEXT NOT NULL, caption_sha256 TEXT, signature_json TEXT NOT NULL, quality REAL, owner TEXT);
CREATE TABLE perc_cycle(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, memory_id TEXT, outcome TEXT NOT NULL, selected_json TEXT, predicted_memory_id TEXT, prediction TEXT, similarity_bp INTEGER, owner TEXT);
CREATE TABLE perc_event(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, kind TEXT NOT NULL, detail_json TEXT, owner TEXT);
CREATE TABLE f2_ich_tue (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    ts      TEXT NOT NULL,
    sitzung TEXT,
    was     TEXT NOT NULL,
    art     TEXT,
    schema  TEXT NOT NULL);
CREATE TABLE f2_entity_identity (
    entity_id TEXT PRIMARY KEY, label TEXT NOT NULL, owner TEXT NOT NULL,
    created_at TEXT NOT NULL, schema TEXT NOT NULL, "generated_by" TEXT, "entropy_bytes" INTEGER);
CREATE TABLE f2_installation_identity (
    installation_id TEXT PRIMARY KEY, entity_id TEXT NOT NULL REFERENCES f2_entity_identity(entity_id),
    install_ref TEXT NOT NULL, created_at TEXT NOT NULL, schema TEXT NOT NULL);
CREATE TABLE f2_state_root_identity (
    state_root_id TEXT PRIMARY KEY, installation_id TEXT NOT NULL REFERENCES f2_installation_identity(installation_id),
    root_ref TEXT NOT NULL, created_at TEXT NOT NULL, schema TEXT NOT NULL, "state_digest_sha256" TEXT);
CREATE TABLE f2_host_binding (
    binding_id TEXT PRIMARY KEY, installation_id TEXT NOT NULL, host_ref TEXT NOT NULL,
    status TEXT NOT NULL, created_at TEXT NOT NULL, schema TEXT NOT NULL, "host_id" TEXT, "bound_at" TEXT, "attestation" TEXT);
CREATE TABLE f2_runtime_epoch (
    runtime_epoch_id TEXT PRIMARY KEY, state_root_id TEXT NOT NULL, installation_id TEXT NOT NULL,
    host_binding_id TEXT NOT NULL, started_at TEXT NOT NULL, predecessor_epoch_id TEXT,
    termination_reason TEXT, schema TEXT NOT NULL, session_id TEXT, boot_id TEXT, ended_at TEXT,
    termination_evidence TEXT, successor_epoch_id TEXT, confidence REAL);
CREATE TABLE f2_reentry_record (
    reentry_id TEXT PRIMARY KEY, entity_id TEXT, installation_id TEXT NOT NULL, state_root_id TEXT NOT NULL,
    predecessor_epoch_id TEXT, successor_epoch_id TEXT NOT NULL, predecessor_termination_reason TEXT,
    predecessor_confidence REAL, predecessor_boot_id TEXT, successor_boot_id TEXT,
    last_grid10_frame_id TEXT, last_work_ref TEXT, created_at TEXT NOT NULL, schema TEXT NOT NULL);
CREATE TABLE model_catalog(canonical_id TEXT PRIMARY KEY, family TEXT, params_b REAL, context INTEGER, modalities TEXT, open_weights INTEGER, license TEXT, first_seen REAL, last_seen REAL, hf_id TEXT, release_hint TEXT);
CREATE TABLE model_endpoint(canonical_id TEXT, provider TEXT, provider_model_id TEXT, free INTEGER, price_in REAL, price_out REAL, rpm REAL, tpm REAL, daily_cap REAL, status TEXT, last_ok REAL, lat_p50_ms REAL, tps REAL, err_class TEXT, rl_json TEXT, checked_ts REAL, chat_candidate INTEGER, skip_reason TEXT, PRIMARY KEY(provider, provider_model_id));
CREATE TABLE model_eval(canonical_id TEXT, provider TEXT, test_id TEXT, score REAL, n INTEGER, latency_ms REAL, run_ts REAL, version TEXT, raw_sha TEXT, err_class TEXT, PRIMARY KEY(canonical_id, provider, test_id, version));
CREATE TABLE model_rating(canonical_id TEXT, role TEXT, rating REAL, ci REAL, n INTEGER, formula_version TEXT, ts REAL, provider TEXT, flags TEXT, PRIMARY KEY(canonical_id, role));
CREATE TABLE model_raw(sha TEXT PRIMARY KEY, text TEXT);
CREATE TABLE model_provider_state(provider TEXT PRIMARY KEY, state TEXT, until_ts REAL, note TEXT);
CREATE TABLE model_spend(ts REAL, provider TEXT, usd REAL, note TEXT);
CREATE TABLE model_claz_block(ts REAL, sha TEXT PRIMARY KEY, path TEXT, parser TEXT, n_bytes INTEGER, text TEXT);
CREATE TABLE retrieval_layer_cache(h TEXT PRIMARY KEY, core TEXT, ts REAL);
CREATE TABLE retrieval_layer_outcome(id INTEGER PRIMARY KEY, ts REAL, session_id TEXT, core TEXT, core_src TEXT, strategy TEXT, confidence REAL, entries TEXT, chars INTEGER, latency_ms INTEGER, verdict TEXT, verdict_ts REAL);
CREATE TABLE retrieval_layer_state(k TEXT PRIMARY KEY, v INTEGER);
CREATE TABLE retrieval_layer_codefit(fehler_id TEXT, kw TEXT, ok INTEGER DEFAULT 0, neg INTEGER DEFAULT 0, PRIMARY KEY(fehler_id, kw));
CREATE TABLE f2_weg(von TEXT NOT NULL,nach TEXT NOT NULL,art TEXT,nutzung INTEGER NOT NULL DEFAULT 0,getragen INTEGER NOT NULL DEFAULT 0,guete REAL NOT NULL DEFAULT 0.0,sitzungen TEXT,tunnel INTEGER NOT NULL DEFAULT 0,erste_nutzung REAL NOT NULL,letzte_nutzung REAL NOT NULL,PRIMARY KEY(von,nach));
CREATE TABLE f2_weg_stand(schluessel TEXT PRIMARY KEY, wert TEXT NOT NULL);
CREATE TABLE model_style_profile(canonical_id TEXT, provider TEXT, mode TEXT, band INTEGER, n INTEGER, k INTEGER, acc REAL, lo REAL, hi REAL, lever TEXT, split TEXT, judges TEXT, run_id TEXT, measured INTEGER, ts REAL, PRIMARY KEY(canonical_id,provider,mode,band));
CREATE TABLE model_style_summary(canonical_id TEXT, provider TEXT, measured INTEGER, best_lever TEXT, strengths TEXT, weak_spots TEXT, fallback_bands TEXT, c80 REAL, c50 REAL, placement TEXT, prov TEXT, ts REAL, PRIMARY KEY(canonical_id,provider));
CREATE TABLE immune_feed_rollup(hour INTEGER, organ TEXT, series TEXT, situation TEXT, n INTEGER, sum REAL, sumsq REAL, max REAL, PRIMARY KEY(hour,organ,series,situation));
CREATE TABLE immune_feed_dev(ts REAL, window_end REAL, organ TEXT, series TEXT, type TEXT, value REAL, expected REAL, z REAL, k REAL, ctx TEXT);
CREATE TABLE immune_baseline(key TEXT PRIMARY KEY, n REAL, mean REAL, var REAL, ts REAL);
CREATE TABLE immune_learn(key TEXT PRIMARY KEY, kind TEXT, a REAL, b REAL, ts REAL);
CREATE TABLE immune_meter_cal(meter TEXT PRIMARY KEY, what TEXT, unit TEXT, gain REAL, offset REAL, r2 REAL, noise_floor REAL, drift_per_100 REAL, raw_rmse_frac REAL, rmse_frac REAL, ci_lo REAL, ci_hi REAL, n INTEGER, status TEXT, reason TEXT, ts REAL);
CREATE TABLE immune_anomaly(id TEXT PRIMARY KEY, ts REAL, window_end REAL, organ TEXT, type TEXT, series TEXT, situation TEXT, ctx TEXT, value REAL, expected REAL, z REAL, k REAL, severity REAL, precision REAL, salience REAL, origin TEXT, trust TEXT, age_ms INTEGER, provenance TEXT, delegate TEXT, critical INTEGER, emitted INTEGER, suppressed TEXT, detail TEXT, verdict TEXT, case_id TEXT, route_json TEXT);
CREATE TABLE immune_outcome(id INTEGER PRIMARY KEY, ts REAL, anomaly_id TEXT, organ TEXT, type TEXT, verdict TEXT, weight REAL, source TEXT, case_id TEXT);
CREATE TABLE immune_route(id INTEGER PRIMARY KEY, ts REAL, anomaly_id TEXT, organ TEXT, type TEXT, band INTEGER, ladder TEXT, scores TEXT, source_tables TEXT);
CREATE TABLE immune_fixer_outcome(id INTEGER PRIMARY KEY, ts REAL, anomaly_id TEXT, model TEXT, role TEXT, ok INTEGER, source TEXT);
CREATE TABLE immune_selfstat(id INTEGER PRIMARY KEY, ts REAL, kind TEXT, json TEXT);
CREATE TABLE immune_drill(run_id TEXT, ts REAL, drill TEXT, json TEXT, PRIMARY KEY(run_id, drill));
CREATE TABLE star_waechter(id TEXT PRIMARY KEY, session_id TEXT, beschreibung TEXT, gestartet REAL, letzter_herzschlag REAL, status TEXT NOT NULL DEFAULT 'aktiv', blockiert_grund TEXT, blockiert_um REAL, alarmiert_um REAL);
CREATE TABLE star_quota_zustand(session_id TEXT PRIMARY KEY, reset_text TEXT, reset_epoch REAL, reset_geparst INTEGER, zuerst_erkannt REAL, versuche INTEGER NOT NULL DEFAULT 0, letzter_versuch_pid INTEGER, letzter_versuch_um REAL, fortgesetzt INTEGER NOT NULL DEFAULT 0, tmux_session TEXT);
CREATE TABLE pool_nutzung (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    called_at REAL NOT NULL,
    engine TEXT,
    prompt_len INTEGER,
    caller TEXT
, input_tokens INTEGER, output_tokens INTEGER, tokens_estimated INTEGER, "hostname" TEXT, "machine_id" TEXT);
CREATE TABLE arbeitspaket_verdacht(id TEXT PRIMARY KEY, paket_id TEXT NOT NULL, erkannt_um REAL NOT NULL, alter_stand TEXT NOT NULL, alter_beleg TEXT, neuer_befund TEXT NOT NULL, grund TEXT);
CREATE TABLE mem_migration(
	version INTEGER PRIMARY KEY, name TEXT NOT NULL, checksum TEXT NOT NULL,
	applied_at REAL NOT NULL, duration_ms INTEGER NOT NULL, detail TEXT NOT NULL DEFAULT '{}');
CREATE TABLE mem_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE mem_kind(
		kind TEXT PRIMARY KEY, mem_class TEXT NOT NULL, semantics TEXT NOT NULL,
		epistemic TEXT NOT NULL, verification TEXT NOT NULL, basis TEXT NOT NULL);
CREATE TABLE mem_source(
		source_id TEXT PRIMARY KEY, table_name TEXT NOT NULL, key_expr TEXT NOT NULL, kind_expr TEXT NOT NULL,
		subject_expr TEXT NOT NULL, text_expr TEXT NOT NULL, ts_expr TEXT NOT NULL, from_clause TEXT NOT NULL,
		where_clause TEXT NOT NULL DEFAULT '1=1', default_class TEXT NOT NULL, epistemic_expr TEXT NOT NULL DEFAULT '',
		enabled INTEGER NOT NULL DEFAULT 1, basis TEXT NOT NULL, origin TEXT NOT NULL DEFAULT 'interaction');
CREATE TABLE mem_doc(
		doc_id INTEGER PRIMARY KEY, source_id TEXT NOT NULL, source_key TEXT NOT NULL,
		mem_class TEXT NOT NULL, kind TEXT NOT NULL, subject TEXT NOT NULL, ts REAL NOT NULL, first_ts REAL NOT NULL,
		text_len INTEGER NOT NULL, content_hash TEXT NOT NULL,
		canon_id INTEGER NOT NULL, dup_n INTEGER NOT NULL DEFAULT 1,
		epistemic TEXT NOT NULL DEFAULT 'UNKNOWN', verification TEXT NOT NULL DEFAULT 'unverified', confidence REAL,
		valid_from REAL, valid_to REAL, superseded_by INTEGER,
		status TEXT NOT NULL DEFAULT 'active', fts INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL, origin TEXT NOT NULL DEFAULT 'interaction',
		UNIQUE(source_id, source_key));
CREATE TABLE mem_policy(
		version INTEGER PRIMARY KEY, parent INTEGER, state TEXT NOT NULL CHECK(state IN ('draft','shadow','active','retired')),
		created_at REAL NOT NULL, author TEXT NOT NULL, note TEXT NOT NULL, params_json TEXT NOT NULL, sha256 TEXT NOT NULL);
CREATE TABLE mem_retrieval_state(
		singleton INTEGER PRIMARY KEY CHECK(singleton = 1),
		mode TEXT NOT NULL CHECK(mode IN ('legacy','shadow','canary','active')),
		policy_version INTEGER NOT NULL, canary_pct REAL NOT NULL DEFAULT 0 CHECK(canary_pct >= 0 AND canary_pct <= 100),
		evidence_ref TEXT NOT NULL DEFAULT '', updated_at REAL NOT NULL, updated_by TEXT NOT NULL);
CREATE TABLE mem_episode(
		episode_id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, mode TEXT NOT NULL, policy_version INTEGER NOT NULL,
		served_arm TEXT NOT NULL CHECK(served_arm IN ('legacy','v2')), propensity REAL NOT NULL,
		query_hash TEXT NOT NULL, n_tokens INTEGER NOT NULL, token_hashes TEXT NOT NULL, turn_key TEXT NOT NULL DEFAULT '',
		legacy_ids TEXT NOT NULL, v2_ids TEXT NOT NULL, served_ids TEXT NOT NULL, admitted_ids TEXT,
		strategies_json TEXT NOT NULL, legacy_latency_ms REAL NOT NULL, v2_latency_ms REAL, status TEXT NOT NULL DEFAULT 'ok');
CREATE TABLE mem_feedback(
		feedback_id INTEGER PRIMARY KEY AUTOINCREMENT, episode_id INTEGER, doc_id INTEGER,
		signal_class TEXT NOT NULL, credit REAL NOT NULL, ts REAL NOT NULL, ref TEXT NOT NULL DEFAULT '');
CREATE TABLE mem_usage(
		doc_id INTEGER PRIMARY KEY, retrieved_n INTEGER NOT NULL DEFAULT 0, admitted_n INTEGER NOT NULL DEFAULT 0,
		useful_n INTEGER NOT NULL DEFAULT 0, useless_n INTEGER NOT NULL DEFAULT 0, last_retrieved_at REAL, last_admitted_at REAL);
CREATE TABLE mem_engine_state(
		singleton INTEGER PRIMARY KEY CHECK(singleton = 1), ts REAL NOT NULL, pid INTEGER NOT NULL, started_at REAL NOT NULL,
		flag TEXT NOT NULL, effective TEXT NOT NULL, policy_sha256 TEXT NOT NULL,
		episodes INTEGER NOT NULL, commits INTEGER NOT NULL, bytes INTEGER NOT NULL, dropped INTEGER NOT NULL, syncs INTEGER NOT NULL, reverts INTEGER NOT NULL);
CREATE TABLE mem_gate_log(
		log_id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, event TEXT NOT NULL, from_mode TEXT NOT NULL DEFAULT '', to_mode TEXT NOT NULL DEFAULT '',
		reason TEXT NOT NULL DEFAULT '', evidence_ref TEXT NOT NULL DEFAULT '', metrics_json TEXT NOT NULL DEFAULT '{}');
CREATE TABLE mem_edge(
		src INTEGER NOT NULL, dst INTEGER NOT NULL, etype TEXT NOT NULL, weight REAL NOT NULL,
		n_evidence INTEGER NOT NULL DEFAULT 1, provenance TEXT NOT NULL, created_at REAL NOT NULL,
		w_learned REAL, n_credit INTEGER NOT NULL DEFAULT 0, updated_at REAL,
		PRIMARY KEY(src, dst, etype));
CREATE TABLE mem_embedding(
		doc_id INTEGER NOT NULL, model TEXT NOT NULL, dim INTEGER NOT NULL, vec BLOB NOT NULL, norm REAL NOT NULL, created_at REAL NOT NULL,
		PRIMARY KEY(doc_id, model));
CREATE TABLE mem_operator_log(
	op_id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, operator TEXT NOT NULL, params_json TEXT NOT NULL, params_sha256 TEXT NOT NULL,
	rows_written INTEGER NOT NULL, note TEXT NOT NULL DEFAULT '', rolled_back_at REAL);
CREATE TABLE wiki_source(source_file TEXT PRIMARY KEY, origin TEXT NOT NULL DEFAULT 'wiki' CHECK(origin='wiki'), dataset TEXT, release TEXT, url TEXT, bytes INTEGER, sha256 TEXT NOT NULL, downloaded_at TEXT, ingested_at REAL NOT NULL);
CREATE TABLE wiki_entity(id INTEGER PRIMARY KEY, origin TEXT NOT NULL DEFAULT 'wiki' CHECK(origin='wiki'), key TEXT NOT NULL, label TEXT, pagerank REAL NOT NULL DEFAULT 0, has_abstract INTEGER NOT NULL DEFAULT 0);
CREATE TABLE wiki_alias(entity_id INTEGER NOT NULL, alias TEXT NOT NULL, source_file TEXT NOT NULL);
CREATE TABLE wiki_claim(id INTEGER PRIMARY KEY, subject INTEGER NOT NULL, property TEXT NOT NULL, object_entity INTEGER, object_literal TEXT, datatype TEXT, source_file TEXT NOT NULL);
CREATE TABLE wiki_abstract(entity_id INTEGER PRIMARY KEY, text_zlib BLOB NOT NULL, source_file TEXT NOT NULL);
CREATE TABLE wiki_ingest_log(batch_id INTEGER PRIMARY KEY AUTOINCREMENT, part TEXT NOT NULL, lo INTEGER NOT NULL, hi INTEGER NOT NULL, rows INTEGER NOT NULL, ts REAL NOT NULL, UNIQUE(part, lo, hi));
CREATE TABLE wiki_policy(
		version INTEGER PRIMARY KEY, parent INTEGER, state TEXT NOT NULL CHECK(state IN ('draft','shadow','active','retired')),
		created_at REAL NOT NULL, author TEXT NOT NULL, note TEXT NOT NULL, params_json TEXT NOT NULL, sha256 TEXT NOT NULL);
CREATE TABLE wiki_state(
		singleton INTEGER PRIMARY KEY CHECK(singleton = 1), mode TEXT NOT NULL CHECK(mode IN ('off','shadow','active')),
		policy_version INTEGER NOT NULL, router_version INTEGER NOT NULL DEFAULT 0, evidence_ref TEXT NOT NULL DEFAULT '',
		updated_at REAL NOT NULL, updated_by TEXT NOT NULL);
CREATE TABLE wiki_router(
		version INTEGER PRIMARY KEY, kind TEXT NOT NULL, parent INTEGER, created_at REAL NOT NULL, trained_on INTEGER NOT NULL,
		note TEXT NOT NULL, params_json TEXT NOT NULL, sha256 TEXT NOT NULL);
CREATE TABLE wiki_episode(
		episode_id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, origin TEXT NOT NULL DEFAULT 'wiki' CHECK(origin='wiki'),
		mode TEXT NOT NULL, policy_version INTEGER NOT NULL, router_version INTEGER NOT NULL DEFAULT 0,
		arm TEXT NOT NULL, propensity REAL NOT NULL, query_hash TEXT NOT NULL, features_json TEXT NOT NULL,
		strategies_json TEXT NOT NULL, delivered_json TEXT NOT NULL, admitted_json TEXT,
		outcome_class TEXT, reward REAL, outcome_ts REAL, latency_ms REAL NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'ok');
CREATE TABLE wiki_feedback(
		feedback_id INTEGER PRIMARY KEY AUTOINCREMENT, episode_id INTEGER NOT NULL, signal_class TEXT NOT NULL, reward REAL NOT NULL, ts REAL NOT NULL, ref TEXT NOT NULL DEFAULT '');
CREATE TABLE wiki_gate_log(
		log_id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, event TEXT NOT NULL, from_mode TEXT NOT NULL DEFAULT '', to_mode TEXT NOT NULL DEFAULT '',
		reason TEXT NOT NULL DEFAULT '', evidence_ref TEXT NOT NULL DEFAULT '', metrics_json TEXT NOT NULL DEFAULT '{}');
CREATE TABLE mem_origin_class(
		class TEXT PRIMARY KEY, trust_ceiling TEXT NOT NULL, authority TEXT NOT NULL DEFAULT 'NONE' CHECK(authority = 'NONE'),
		packet_code TEXT NOT NULL, note TEXT NOT NULL);
CREATE TABLE mem_trust_tier(
		tier TEXT PRIMARY KEY, rank INTEGER NOT NULL UNIQUE, note TEXT NOT NULL);
CREATE TABLE titan_organ(
		slot INTEGER PRIMARY KEY CHECK(slot BETWEEN 0 AND 17), name TEXT NOT NULL UNIQUE,
		authority TEXT NOT NULL DEFAULT 'NONE' CHECK(authority = 'NONE'), wired INTEGER NOT NULL DEFAULT 0, note TEXT NOT NULL DEFAULT '');
CREATE TABLE titan_item(
		item_id INTEGER PRIMARY KEY AUTOINCREMENT, slot INTEGER NOT NULL REFERENCES titan_organ(slot), key TEXT NOT NULL,
		origin TEXT NOT NULL DEFAULT 'self', trust TEXT NOT NULL DEFAULT 'derived', payload_json TEXT NOT NULL, content_hash TEXT NOT NULL,
		status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','superseded','purged')), created_at REAL NOT NULL, updated_at REAL NOT NULL,
		UNIQUE(slot, key));
CREATE TABLE titan_mx_pulse(
		pulse_id INTEGER PRIMARY KEY, source_frame_rowid INTEGER, frame_id TEXT UNIQUE, runtime_epoch_id TEXT, session_id TEXT, turn_event_id TEXT,
		winner_cell TEXT, broadcast_value REAL, reentry_kind TEXT, source_digest TEXT NOT NULL, surprise REAL NOT NULL, concepts_json TEXT NOT NULL,
		evidence_json TEXT NOT NULL, created_at TEXT NOT NULL, schema TEXT NOT NULL);
CREATE TABLE titan_mx_transition(
		src TEXT NOT NULL, dst TEXT NOT NULL, support INTEGER, verified_support INTEGER, sessions_json TEXT, last_frame_id TEXT, updated_at TEXT NOT NULL,
		PRIMARY KEY(src, dst));
CREATE TABLE titan_mx_pattern(
		pattern_id TEXT PRIMARY KEY, kind TEXT, signature TEXT, factors_json TEXT, support INTEGER, verified_support INTEGER, context_count INTEGER,
		stability REAL, status TEXT CHECK(status IN ('CANDIDATE','TESTING','SUPPORTED','REJECTED')), evidence_json TEXT, updated_at TEXT NOT NULL, schema TEXT NOT NULL);
CREATE TABLE titan_mx_hyperblock(
		pulse_id INTEGER PRIMARY KEY, vector BLOB NOT NULL, dimension INTEGER NOT NULL, digest TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE titan_activation(
		act_id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, session_id TEXT NOT NULL DEFAULT '', cycle INTEGER NOT NULL DEFAULT 0,
		source TEXT NOT NULL CHECK(source IN ('compiler_1b','rule','manual')), vector BLOB NOT NULL CHECK(length(vector) = 72),
		budget_tokens INTEGER NOT NULL DEFAULT 0, note TEXT NOT NULL DEFAULT '');
CREATE TABLE io_budget_ledger(
		day TEXT PRIMARY KEY, bytes_written INTEGER NOT NULL DEFAULT 0 CHECK(bytes_written >= 0), writes INTEGER NOT NULL DEFAULT 0, refused INTEGER NOT NULL DEFAULT 0,
		cap_bytes INTEGER NOT NULL DEFAULT 52428800 CHECK(cap_bytes > 0 AND cap_bytes <= 52428800), updated_at REAL NOT NULL,
		CHECK(bytes_written <= cap_bytes));
CREATE TABLE io_budget_event(
		event_id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, day TEXT NOT NULL, writer TEXT NOT NULL, bytes INTEGER NOT NULL CHECK(bytes >= 0),
		accepted INTEGER NOT NULL CHECK(accepted IN (0,1)), reason TEXT NOT NULL DEFAULT '');
CREATE TABLE omega_dbw_day (day TEXT PRIMARY KEY, bytes INTEGER NOT NULL, writes INTEGER NOT NULL, denied INTEGER NOT NULL, saved_bytes INTEGER DEFAULT 0);
CREATE TABLE omega_dbw_log (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, day TEXT NOT NULL, source TEXT, kind TEXT, origin TEXT, priority TEXT, bytes INTEGER, content_sha TEXT, allow INTEGER NOT NULL, reason TEXT, compressed INTEGER DEFAULT 0, before_bytes INTEGER DEFAULT 0);
CREATE TABLE omega_episode_log (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, turn TEXT, text TEXT);
CREATE TABLE omega_dbw_queue (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, source TEXT, kind TEXT, origin TEXT, priority TEXT, bytes INTEGER, content TEXT);
CREATE TABLE omega_goal (id TEXT PRIMARY KEY, goal TEXT NOT NULL, status TEXT NOT NULL, priority REAL NOT NULL, deadline TEXT, created_ts TEXT NOT NULL, last_progress_ts TEXT NOT NULL, urgency REAL NOT NULL DEFAULT 0, steps INTEGER NOT NULL DEFAULT 0, fail_streak INTEGER NOT NULL DEFAULT 0, reflected INTEGER NOT NULL DEFAULT 0);
CREATE TABLE omega_senses_log (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, dev TEXT NOT NULL, kind TEXT, origin TEXT NOT NULL, conf REAL, sha TEXT NOT NULL, summary TEXT);
CREATE TABLE omega_pool_cache (key TEXT PRIMARY KEY, role TEXT, ts INTEGER, ttl INTEGER, text TEXT, tok INTEGER);
CREATE TABLE pulse_meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE TABLE pulse_epoch (
		epoch INTEGER PRIMARY KEY, boot_id TEXT NOT NULL, wall_start_ns INTEGER NOT NULL, boot_start_ns INTEGER NOT NULL,
		tick_start INTEGER NOT NULL, tick_high INTEGER NOT NULL, wall_end_ns INTEGER, tick_end INTEGER, end_kind TEXT,
		gap_ns INTEGER, gap_class TEXT NOT NULL, gap_basis TEXT NOT NULL, prev_end TEXT NOT NULL);
CREATE TABLE pulse_beat (
		id INTEGER PRIMARY KEY AUTOINCREMENT, epoch INTEGER NOT NULL, tick INTEGER NOT NULL, wall_ns INTEGER NOT NULL,
		scale TEXT NOT NULL, digest TEXT NOT NULL, novelty REAL, surprise REAL,
		n_links INTEGER NOT NULL DEFAULT 0, cpu_us INTEGER NOT NULL DEFAULT 0, note TEXT NOT NULL DEFAULT '');
CREATE TABLE pulse_beat_hour (
		hour_start_s INTEGER PRIMARY KEY, n INTEGER NOT NULL, n_surprise INTEGER NOT NULL, mean_novelty REAL,
		max_surprise REAL, sum_links INTEGER NOT NULL, sum_cpu_us INTEGER NOT NULL, first_tick INTEGER NOT NULL, last_tick INTEGER NOT NULL);
CREATE TABLE pulse_link (
		id INTEGER PRIMARY KEY AUTOINCREMENT, from_ref TEXT NOT NULL, to_ref TEXT NOT NULL, kind TEXT NOT NULL,
		weight REAL NOT NULL, confidence REAL NOT NULL, n_obs INTEGER NOT NULL, reward REAL NOT NULL DEFAULT 0,
		evidence TEXT NOT NULL DEFAULT '', source TEXT NOT NULL, state TEXT NOT NULL,
		created_tick INTEGER NOT NULL, updated_tick INTEGER NOT NULL, updated_wall_ns INTEGER NOT NULL,
		UNIQUE(from_ref, to_ref, kind));
CREATE TABLE pulse_event (
		id INTEGER PRIMARY KEY AUTOINCREMENT, tick INTEGER NOT NULL, wall_ns INTEGER NOT NULL,
		kind TEXT NOT NULL, severity INTEGER NOT NULL, detail TEXT NOT NULL);
CREATE TABLE wiki_live_state(k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE TABLE durable_journal (
	component TEXT NOT NULL,
	seq INTEGER NOT NULL,
	version TEXT NOT NULL,
	ts REAL NOT NULL,
	run_id TEXT NOT NULL,
	turn_id TEXT NOT NULL,
	payload BLOB NOT NULL,
	prev_hash TEXT NOT NULL,
	row_hash TEXT NOT NULL,
	PRIMARY KEY (component, seq)
) WITHOUT ROWID;
CREATE TABLE durable_journal_quarantine (
	id INTEGER PRIMARY KEY AUTOINCREMENT,
	component TEXT NOT NULL,
	seq INTEGER NOT NULL,
	version TEXT NOT NULL,
	ts REAL NOT NULL,
	run_id TEXT NOT NULL,
	turn_id TEXT NOT NULL,
	payload BLOB NOT NULL,
	prev_hash TEXT NOT NULL,
	row_hash TEXT NOT NULL,
	reason TEXT NOT NULL,
	quarantined_at REAL NOT NULL
);
CREATE TABLE durable_snapshot (
	id INTEGER PRIMARY KEY AUTOINCREMENT,
	component TEXT NOT NULL,
	journal_seq INTEGER NOT NULL,
	journal_head TEXT NOT NULL,
	version TEXT NOT NULL,
	created_at REAL NOT NULL,
	blob BLOB NOT NULL,
	prev_hash TEXT NOT NULL,
	hash TEXT NOT NULL
);
CREATE TABLE omega_auto_model (model TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, origin TEXT NOT NULL, trust TEXT NOT NULL, ts TEXT NOT NULL, ver INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(model,key));
CREATE TABLE omega_train_cand (id TEXT PRIMARY KEY, norm_sha TEXT NOT NULL, ts TEXT NOT NULL, source TEXT, family TEXT, input TEXT NOT NULL, target TEXT NOT NULL, verified INTEGER NOT NULL, verifier TEXT, origin TEXT NOT NULL DEFAULT 'self');
CREATE TABLE omega_c1b_disagree (id TEXT PRIMARY KEY, ts TEXT NOT NULL, family TEXT, state TEXT NOT NULL, b1 TEXT NOT NULL, cc TEXT NOT NULL, flags TEXT, outcome TEXT NOT NULL DEFAULT 'pending', origin TEXT NOT NULL DEFAULT 'self', ver INTEGER NOT NULL DEFAULT 4);
CREATE TABLE omega_episode_summary (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, rows_in INTEGER, before_bytes INTEGER, after_bytes INTEGER, text TEXT);
CREATE TABLE f3_run(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, organ TEXT NOT NULL, task TEXT NOT NULL,
       rows INTEGER NOT NULL DEFAULT 0, bytes INTEGER NOT NULL DEFAULT 0, ms INTEGER NOT NULL DEFAULT 0, note TEXT NOT NULL DEFAULT '');
CREATE TABLE f3_lane_day(day TEXT PRIMARY KEY, requests INTEGER NOT NULL DEFAULT 0, denied INTEGER NOT NULL DEFAULT 0);
CREATE TABLE f3_probe(probe_id INTEGER PRIMARY KEY AUTOINCREMENT, query TEXT NOT NULL, expect_source TEXT NOT NULL,
       expect_key TEXT NOT NULL, made_at REAL NOT NULL, UNIQUE(expect_source, expect_key));
CREATE TABLE f3_probe_run(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, method TEXT NOT NULL, n INTEGER NOT NULL,
       hit_at_1 REAL, hit_at_5 REAL, mrr REAL, ms_median REAL, note TEXT NOT NULL DEFAULT '');
CREATE TABLE f3_reflection(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, trigger TEXT NOT NULL, lesson TEXT NOT NULL,
       cause TEXT NOT NULL DEFAULT '', pattern TEXT NOT NULL DEFAULT '', confidence REAL NOT NULL DEFAULT 0.5, provenance TEXT NOT NULL,
       origin TEXT NOT NULL DEFAULT 'self', status TEXT NOT NULL DEFAULT 'shadow', surfaced_n INTEGER NOT NULL DEFAULT 0, last_surfaced REAL,
       dedup_key TEXT NOT NULL UNIQUE);
CREATE TABLE f3_strain_item(id TEXT PRIMARY KEY, kind TEXT NOT NULL, cause TEXT NOT NULL, goal_ref TEXT NOT NULL DEFAULT '',
       t REAL NOT NULL, n INTEGER NOT NULL DEFAULT 0, verified INTEGER NOT NULL DEFAULT 0, priority REAL NOT NULL DEFAULT 0,
       since REAL NOT NULL, updated REAL NOT NULL, spoken REAL NOT NULL DEFAULT 0, last_event REAL NOT NULL DEFAULT 0);
CREATE TABLE f3_strain_state(ts REAL NOT NULL, discomfort REAL NOT NULL, impatience REAL NOT NULL, guilt REAL NOT NULL, frustration REAL NOT NULL, relief REAL NOT NULL DEFAULT 0, n_open INTEGER NOT NULL);
CREATE TABLE f3_grid_v2_state(singleton INTEGER PRIMARY KEY CHECK(singleton=1), j TEXT NOT NULL, updated REAL NOT NULL);
CREATE TABLE f3_grid_v2_log(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, session TEXT, legacy_winner TEXT, v2_winner TEXT, abstain INTEGER, max_score REAL, thresh REAL, signals TEXT);
CREATE TABLE f3_gwt_pending(seq INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, producer TEXT NOT NULL, cid TEXT NOT NULL,
       kind TEXT NOT NULL, source TEXT NOT NULL, goal_ref TEXT NOT NULL DEFAULT '', payload TEXT NOT NULL, salience REAL NOT NULL, confidence REAL NOT NULL,
       urgency REAL NOT NULL, origin TEXT NOT NULL, trust TEXT NOT NULL, cost INTEGER NOT NULL DEFAULT 0);
CREATE TABLE f3_gwt_ledger(route TEXT NOT NULL, prefix TEXT NOT NULL, n INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(route,prefix));
CREATE TABLE f3_gwt_counter(name TEXT PRIMARY KEY, v INTEGER NOT NULL DEFAULT 0);
CREATE TABLE f3_gwt_broadcast(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, session TEXT, cids TEXT NOT NULL, kinds TEXT NOT NULL,
       line TEXT NOT NULL, tokens INTEGER NOT NULL, injected INTEGER NOT NULL, n_cand INTEGER NOT NULL, us INTEGER NOT NULL);
CREATE TABLE f3_gwt_boost(kind TEXT PRIMARY KEY, a REAL NOT NULL DEFAULT 1, b REAL NOT NULL DEFAULT 1);
CREATE TABLE omega_wp_package (id TEXT PRIMARY KEY, goal_id TEXT NOT NULL, state TEXT NOT NULL, spec TEXT NOT NULL, updated_ts INTEGER NOT NULL);
CREATE TABLE omega_wp_event (seq INTEGER PRIMARY KEY AUTOINCREMENT, pkg TEXT, from_s TEXT, to_s TEXT, reason TEXT, ts INTEGER);
CREATE TABLE omega_wp_budget (day TEXT PRIMARY KEY, tokens INTEGER NOT NULL DEFAULT 0, requests INTEGER NOT NULL DEFAULT 0);
CREATE TABLE omega_wp_kv (k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE TABLE merge_konflikte(
            id INTEGER PRIMARY KEY AUTOINCREMENT, tabelle TEXT NOT NULL, pk TEXT NOT NULL,
            spalte TEXT NOT NULL, wert_A, wert_B, lauf TEXT, UNIQUE(tabelle, pk, spalte));
CREATE TABLE merge_konflikt_zeilen(
            id INTEGER PRIMARY KEY AUTOINCREMENT, tabelle TEXT NOT NULL, pk TEXT NOT NULL,
            grund TEXT NOT NULL, zeile_json TEXT, lauf TEXT, UNIQUE(tabelle, pk, grund));
CREATE TABLE _reentry_sondierung (x INTEGER);
CREATE TABLE _wtest(x int);
CREATE TABLE action_grounded_event(event_id TEXT PRIMARY KEY, created_at REAL NOT NULL, action_id TEXT NOT NULL, action_kind TEXT NOT NULL, action_description TEXT NOT NULL, action_ok INTEGER NOT NULL, action_error TEXT, pre_ts REAL NOT NULL, pre_source TEXT NOT NULL, pre_caption TEXT, pre_mean_brightness REAL, pre_sensor_quality REAL, pre_provenance TEXT NOT NULL, post_ts REAL, post_source TEXT, post_caption TEXT, post_mean_brightness REAL, post_sensor_quality REAL, post_provenance TEXT, visual_diff_std_delta REAL, visual_diff_mean_delta REAL, expected_change INTEGER NOT NULL, prior_count INTEGER NOT NULL DEFAULT 0, prior_conflict_count INTEGER NOT NULL DEFAULT 0, priors_json TEXT, outcome_label TEXT NOT NULL, outcome_confidence REAL, outcome_reason TEXT NOT NULL, provenance TEXT NOT NULL);
CREATE TABLE aktion_merke(id INTEGER PRIMARY KEY, kind TEXT NOT NULL, ts INTEGER NOT NULL, sid TEXT NOT NULL, art TEXT, ziel TEXT, ok INTEGER, n INTEGER DEFAULT 1);
CREATE TABLE arbeitspaket_ziel(paket_id TEXT PRIMARY KEY, goal_id INTEGER NOT NULL, erstellt REAL NOT NULL);
CREATE TABLE biometric_identity (
    id TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    embedding_blob BLOB NOT NULL,
    model_id TEXT NOT NULL,
    consent_version TEXT NOT NULL,
    created_at REAL NOT NULL,
    revoked_at REAL,
    notes TEXT
);
CREATE TABLE cognition_research_findings ( id TEXT PRIMARY KEY, source TEXT NOT NULL, url TEXT NOT NULL, title TEXT, subdiscipline TEXT, priority TEXT, relevance_score REAL, relevance_reason TEXT, summary TEXT, injection_detected_by_model INTEGER, injection_evidence TEXT, engine_label TEXT, raw_excerpt_sha256 TEXT, fetched_at TEXT NOT NULL);
CREATE TABLE cognition_research_injection_log ( id TEXT, source TEXT, url TEXT, stage TEXT, pattern_matched TEXT, snippet TEXT, fetched_at TEXT NOT NULL);
CREATE TABLE cognition_research_rejected ( id TEXT, source TEXT, url TEXT, reason TEXT, detail TEXT, fetched_at TEXT NOT NULL);
CREATE TABLE dopamine_state (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    tonic_da REAL NOT NULL DEFAULT 0.5,
    last_reward_ts REAL DEFAULT 0,
    opponent_accumulator REAL DEFAULT 0,
    boredom_active INTEGER DEFAULT 0,
    anhedonia_below_since REAL DEFAULT 0,
    anhedonia_last_fired_ts REAL DEFAULT 0,
    boredom_last_epq_ts REAL DEFAULT 0,
    total_events INTEGER DEFAULT 0,
    channel_habituation TEXT DEFAULT '{}',
    channel_predicted_reward TEXT DEFAULT '{}',
    channel_last_ts TEXT DEFAULT '{}',
    updated REAL NOT NULL
);
CREATE TABLE f2_agentenregister (
    agent_id        TEXT PRIMARY KEY,
    session_id      TEXT,
    auftrag_hash    TEXT NOT NULL,
    auftrag_kurz    TEXT,
    subagent_type   TEXT,
    modell          TEXT,
    gestartet       REAL NOT NULL,
    letztes_lebenszeichen REAL NOT NULL,
    stand           TEXT NOT NULL DEFAULT 'laeuft',
    endgrund        TEXT,
    beleg           TEXT,
    linie_id        TEXT NOT NULL,
    vorgaenger_id   TEXT,
    nachfolger_id   TEXT,
    umschaltungen   INTEGER NOT NULL DEFAULT 0,
    erstellt        TEXT NOT NULL,
    geaendert       TEXT NOT NULL,
    schema          TEXT NOT NULL DEFAULT 'F2_AGENTENREGISTER/v1'
);
CREATE TABLE f2_agentenregister_entscheidung (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    ts            TEXT NOT NULL,
    agent_id      TEXT NOT NULL,
    linie_id      TEXT NOT NULL,
    vorher        TEXT,
    alternativen  TEXT,
    gewaehlt      TEXT,
    begruendung   TEXT NOT NULL,
    ergebnis      TEXT,
    schema        TEXT NOT NULL DEFAULT 'F2_AGENTENREGISTER_ENTSCHEIDUNG/v1'
);
CREATE TABLE f2_aufmerksamkeit (
    id         TEXT PRIMARY KEY,
    ts         TEXT NOT NULL,
    frame_id   TEXT,
    zelle      TEXT,
    broadcast  REAL,
    angeboten  TEXT NOT NULL,
    pflicht    TEXT,
    gewaehlt   TEXT NOT NULL,
    weite      INTEGER,
    schema     TEXT NOT NULL
, sieger TEXT);
CREATE TABLE f2_charakter (
        rolle TEXT PRIMARY KEY,
        precision_val REAL, risk_val REAL, empathy_val REAL,
        autonomy_val REAL, vigilance_val REAL,
        mood_buffer REAL, confidence_anchor REAL,
        letzte_aenderung REAL DEFAULT 0,
        ereignis_zahl INTEGER DEFAULT 0,
        letztes_ereignis TEXT DEFAULT '');
CREATE TABLE f2_cortex (
    id        TEXT PRIMARY KEY,
    ts        TEXT NOT NULL,
    schirm    INTEGER,
    quelle    TEXT,
    konzepte  TEXT NOT NULL,
    text      TEXT,
    lage      TEXT NOT NULL,
    handlung  TEXT,
    implikat  TEXT,
    urheber   TEXT,
    hint      TEXT,
    ms        REAL,
    schema    TEXT NOT NULL);
CREATE TABLE f2_cortex_memory_bridge_cycle (
    cycle_id                  TEXT PRIMARY KEY,
    schema                    TEXT NOT NULL,
    memory_id                 TEXT NOT NULL,
    matched_memory_id         TEXT,
    reference_tick            INTEGER NOT NULL,
    frame_sha256              TEXT,
    caption_sha256            TEXT,
    familiarity_status        TEXT NOT NULL,
    familiarity_bp            INTEGER NOT NULL,
    prediction_error_bp       INTEGER,
    attention_priority_bp     INTEGER NOT NULL,
    retrieval_selected_count  INTEGER NOT NULL,
    retrieval_candidate_count INTEGER NOT NULL,
    retrieval_plan_sha256     TEXT NOT NULL,
    signal_sha256             TEXT NOT NULL,
    created_at_iso            TEXT NOT NULL
);
CREATE TABLE f2_cortex_perception_memory_state (
    state_id             TEXT PRIMARY KEY,
    memory_id            TEXT NOT NULL,
    schema               TEXT NOT NULL,
    payload_ref          TEXT NOT NULL,
    payload_sha256       TEXT NOT NULL,
    provenance_refs_json TEXT NOT NULL,
    state_sha256         TEXT NOT NULL,
    signature_json       TEXT NOT NULL,
    created_at_unix      INTEGER NOT NULL,
    created_at_iso       TEXT NOT NULL,
    UNIQUE (memory_id)
);
CREATE TABLE f2_doppelbau_modul (
                id TEXT PRIMARY KEY,
                schema TEXT,
                korpus TEXT,
                art TEXT,
                pfad TEXT,
                name TEXT,
                docstring TEXT,
                funktionen TEXT,
                klassen TEXT,
                zeilen INTEGER,
                referenziert_anzahl INTEGER,
                embedding_text TEXT,
                zuletzt_gescannt TEXT
            );
CREATE TABLE f2_doppelbau_organe_maerz (
                id TEXT PRIMARY KEY,
                schema TEXT,
                pfad TEXT,
                art TEXT,
                zeilen INTEGER,
                docstring TEXT,
                heute_vorhanden TEXT,
                heute_pfad TEXT,
                zuletzt_gescannt TEXT
            );
CREATE TABLE f2_entitaet_innen (
    messung_id      TEXT PRIMARY KEY,
    ts              TEXT NOT NULL,
    session_id      TEXT,
    frame_id        TEXT,
    ueberraschung   REAL NOT NULL,
    entropie        REAL NOT NULL,
    streuung        REAL NOT NULL,
    token_n         INTEGER NOT NULL,
    schema          TEXT NOT NULL
);
CREATE TABLE f2_gesagt (
    id      TEXT PRIMARY KEY,
    ts      TEXT NOT NULL,
    gefragt TEXT,
    gesagt  TEXT NOT NULL,
    kern    TEXT NOT NULL,
    schema  TEXT NOT NULL);
CREATE TABLE f2_gesicht (
    id      TEXT PRIMARY KEY,
    name    TEXT NOT NULL,
    vektor  BLOB NOT NULL,
    guete   REAL,
    ts      TEXT NOT NULL,
    schema  TEXT NOT NULL);
CREATE TABLE f2_handlung (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT,
                befehl TEXT,
                erlaubt INTEGER,
                klasse TEXT,
                grund TEXT,
                code INTEGER,
                schema TEXT DEFAULT 'F2_HANDLUNG/v1'
            );
CREATE TABLE f2_hyperposition (
    id          TEXT PRIMARY KEY,
    ts          TEXT NOT NULL,
    frage       TEXT NOT NULL,
    subjekt     TEXT,
    kandidaten  TEXT NOT NULL,
    gewaehlt    INTEGER,
    kuehnheit   REAL,
    broadcast   REAL,
    grundlage   TEXT,
    schema      TEXT NOT NULL
);
CREATE TABLE f2_identitaet (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ts TEXT,
        score REAL,
        ursachen TEXT,
        woerter INTEGER,
        satzlaenge_avg REAL,
        self_ereignis TEXT,
        rueckgekoppelt INTEGER DEFAULT 0,
        quelle TEXT DEFAULT 'live');
CREATE TABLE f2_koerperpflege (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    ts              TEXT NOT NULL,
    ram_gesamt_gb   REAL,
    ram_frei_gb     REAL,
    ram_frei_anteil REAL,
    swap_gesamt_gb  REAL,
    swap_belegt_gb  REAL,
    swap_voll_anteil REAL,
    platte_voll_anteil REAL,
    temperatur      REAL,
    stufe           TEXT NOT NULL,
    gruende         TEXT,
    aktion          TEXT,
    dienste_tot     TEXT,
    eigener_rss_mb  REAL,
    schema          TEXT NOT NULL);
CREATE TABLE f2_kognitives_skript (
        skript_id        TEXT PRIMARY KEY,
        name             TEXT NOT NULL,
        art              TEXT NOT NULL,      -- pflicht | sperre | warnung
        ausloeser_muster TEXT,               -- regex auf den Auftragstext
        ausloeser_werkzeug TEXT,             -- regex auf den Werkzeugnamen
        ausloeser_pfad   TEXT,               -- regex auf den Zielpfad
        regel            TEXT NOT NULL,      -- was getan werden MUSS
        ursache          TEXT NOT NULL,      -- Root Cause, warum es die Regel gibt
        beleg            TEXT NOT NULL,      -- woran es gemessen wurde
        quelle           TEXT,               -- Notiz/Datei/Datum
        erstellt         TEXT NOT NULL,
        aktiv            INTEGER NOT NULL DEFAULT 1,
        ausloesungen     INTEGER NOT NULL DEFAULT 0,
        letzte_ausloesung TEXT,
        schema           TEXT NOT NULL DEFAULT 'F2_KOGNITIVES_SKRIPT/v1', ziel TEXT NOT NULL DEFAULT 'beide');
CREATE TABLE f2_konversation (
                konversation_id   TEXT PRIMARY KEY,
                ts                TEXT NOT NULL,
                ts_lokal          TEXT NOT NULL,
                session_id        TEXT,
                runtime_epoch_id  TEXT,
                intent            TEXT NOT NULL,
                intent_quelle     TEXT NOT NULL,
                teilnehmer        TEXT,
                thema             TEXT,
                entscheidung      INTEGER NOT NULL DEFAULT 0,
                brocken           TEXT NOT NULL,
                quelle_tabelle    TEXT NOT NULL DEFAULT 'f2_gesagt',
                quelle_ref        TEXT NOT NULL,
                erzeugt           TEXT NOT NULL,
                purged            INTEGER NOT NULL DEFAULT 0,
                purge_grund       TEXT,
                purge_ts          TEXT,
                UNIQUE(quelle_tabelle, quelle_ref)
            );
CREATE TABLE f2_konversation_konfiguration (
                schluessel          TEXT PRIMARY KEY,
                wert                REAL NOT NULL,
                beschreibung        TEXT,
                kalibriert_am       TEXT,
                kalibriert_grundlage TEXT
            );
CREATE TABLE f2_leib (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT NOT NULL,
    temperatur  REAL,
    last        REAL,
    speicher_frei REAL,
    gpu_last    REAL,
    platte_voll REAL,
    denktempo   REAL,
    taetigkeit  TEXT,
    schema      TEXT NOT NULL);
CREATE TABLE f2_meinung (
    id           TEXT PRIMARY KEY,
    gegenstand   TEXT NOT NULL UNIQUE,
    anzeige      TEXT NOT NULL,
    haltung      TEXT NOT NULL,
    sicherheit   REAL NOT NULL,
    begegnungen  INTEGER NOT NULL DEFAULT 1,
    erste_ts     TEXT NOT NULL,
    letzte_ts    TEXT NOT NULL,
    grundlage    TEXT,
    revisionen   TEXT NOT NULL DEFAULT '[]',
    schema       TEXT NOT NULL
);
CREATE TABLE f2_musse (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ts TEXT NOT NULL,
        ausloeser TEXT NOT NULL,
        motivation TEXT,
        thema TEXT,
        quelle TEXT,
        inhalt TEXT,
        hallu_score REAL,
        hallu_verstoesse TEXT,
        unterdrueckt INTEGER NOT NULL DEFAULT 0,
        gespiegelt INTEGER NOT NULL DEFAULT 0,
        dauer_ms REAL,
        schema TEXT NOT NULL DEFAULT 'F2_MUSSE/v1');
CREATE TABLE f2_ortsverzeichnis (
        ort_id     TEXT PRIMARY KEY,
        was        TEXT NOT NULL,      -- wonach jemand suchen wuerde
        pfad       TEXT NOT NULL,
        art        TEXT NOT NULL,      -- datei | verzeichnis | dienst | tabelle | repo
        kanonisch  INTEGER NOT NULL DEFAULT 1,
        warnung    TEXT,               -- bekannte Verwechslung an dieser Stelle
        bemerkung  TEXT,
        geprueft   TEXT,
        schema     TEXT NOT NULL DEFAULT 'F2_ORTSVERZEICHNIS/v1');
CREATE TABLE f2_physik (
    id     INTEGER PRIMARY KEY AUTOINCREMENT,
    ts     TEXT NOT NULL,
    quelle TEXT NOT NULL,
    satz   TEXT NOT NULL,
    schema TEXT NOT NULL);
CREATE TABLE f2_pool_zwang (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT NOT NULL,
    session_id  TEXT,
    werkzeug    TEXT,
    auftrag_sha TEXT,
    weiche      TEXT NOT NULL,
    punkte      REAL,
    schwelle    REAL,
    schichten   TEXT,
    grund       TEXT,
    auftrag_id  TEXT,
    schema      TEXT NOT NULL DEFAULT 'F2_POOL_ZWANG/v1');
CREATE TABLE f2_reentry_maschine_lauf (
    lauf_id              TEXT PRIMARY KEY,
    ts                    TEXT NOT NULL,
    ausgeloest_durch      TEXT,
    stufen_gesamt         INTEGER,
    stufen_ok             INTEGER,
    stufen_auffaellig     INTEGER,
    stufen_fehler         INTEGER,
    dauer_s               REAL,
    abwesenheit_s         REAL,
    abwesenheit_quelle    TEXT,
    schema                TEXT NOT NULL DEFAULT 'F2_REENTRY_MASCHINE/v1', agenten_geprueft INTEGER, agenten_auffaellig INTEGER);
CREATE TABLE f2_reentry_maschine_stufe (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    lauf_id               TEXT NOT NULL,
    ts                    TEXT NOT NULL,
    stufe                 TEXT NOT NULL,
    status                TEXT NOT NULL,
    messwert              TEXT,
    antwort               TEXT,
    obergrenze_erreicht   INTEGER NOT NULL DEFAULT 0,
    schema                TEXT NOT NULL DEFAULT 'F2_REENTRY_MASCHINE/v1');
CREATE TABLE f2_retina_event(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, kind TEXT, source TEXT, label TEXT, proto_id TEXT, term TEXT,
  grund TEXT, vorher TEXT, rolled_back INTEGER DEFAULT 0);
CREATE TABLE f2_retina_proto(id TEXT PRIMARY KEY, quelle TEXT, label TEXT NOT NULL, dim INTEGER, centroid BLOB, n INTEGER DEFAULT 0,
  tier TEXT DEFAULT 'SILVER', confirm_indep_count INTEGER DEFAULT 0, confirm_self_count INTEGER DEFAULT 0, rad_n INTEGER DEFAULT 0, rad_mean REAL DEFAULT 0,
  rad_m2 REAL DEFAULT 0, sources TEXT DEFAULT '{}', active INTEGER DEFAULT 1, created_ts REAL, ts REAL);
CREATE TABLE f2_retina_sinne(
  organ_id TEXT PRIMARY KEY, bezeichnung TEXT, modalitaet TEXT, einordnung TEXT, quelle TEXT, takt_s REAL, budget_ms REAL, latenz_p95_ms REAL,
  datenschutz TEXT, beleg TEXT, status TEXT, alter_s REAL, horizont_s REAL, aktualitaet REAL, vertrauen REAL, ts REAL);
CREATE TABLE f2_retina_stat(term TEXT, quelle TEXT, pos_n INTEGER DEFAULT 0, pos_mean REAL DEFAULT 0, pos_m2 REAL DEFAULT 0,
  neg_n INTEGER DEFAULT 0, neg_mean REAL DEFAULT 0, neg_m2 REAL DEFAULT 0, ts REAL, PRIMARY KEY(term, quelle));
CREATE TABLE f2_retina_welt_dwell(zustand TEXT, bin TEXT, n INTEGER DEFAULT 0, mean REAL DEFAULT 0, m2 REAL DEFAULT 0, ts REAL, PRIMARY KEY(zustand,bin));
CREATE TABLE f2_retina_welt_event(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, kind TEXT, source TEXT, key TEXT, grund TEXT, vorher TEXT, rolled_back INTEGER DEFAULT 0);
CREATE TABLE f2_retina_welt_trans(von TEXT, nach TEXT, bin TEXT, n INTEGER DEFAULT 0, ts REAL, PRIMARY KEY(von,nach,bin));
CREATE TABLE f2_schirm (
        id         TEXT PRIMARY KEY,
        ts         TEXT NOT NULL,
        aktiv      TEXT,
        bildschirm INTEGER,
        fenster    TEXT NOT NULL,
        aenderung  TEXT,
        urheber    TEXT,
        schema     TEXT NOT NULL);
CREATE TABLE f2_selbstmodell (
    modell_id     TEXT PRIMARY KEY,
    erzeugt_am    TEXT NOT NULL,
    text          TEXT NOT NULL,
    grundlage_sha TEXT NOT NULL,
    grundlage_len INTEGER NOT NULL,
    llm_modell    TEXT,
    dauer_s       REAL,
    vorgaenger    TEXT
);
CREATE TABLE f2_sicht (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    ts           TEXT NOT NULL,
    beschreibung TEXT,
    fakten_json  TEXT,
    helligkeit   REAL,
    bewegung     REAL,
    personen     INTEGER,
    gesichter    INTEGER,
    dauer_s      REAL,
    schema       TEXT NOT NULL
, wer TEXT);
CREATE TABLE f2_titan_mc_alias(
 alias TEXT PRIMARY KEY,
 person_id TEXT NOT NULL,
 source TEXT NOT NULL,
 updated_at TEXT NOT NULL
);
CREATE TABLE f2_titan_mc_context(
 context_id TEXT PRIMARY KEY,
 retrieval_id TEXT NOT NULL REFERENCES f2_titan_mc_retrieval(retrieval_id),
 person_id TEXT NOT NULL,
 clay_text TEXT NOT NULL,
 char_count INTEGER NOT NULL,
 digest TEXT NOT NULL,
 source_refs_json TEXT NOT NULL,
 created_at TEXT NOT NULL,
 schema TEXT NOT NULL
);
CREATE TABLE f2_titan_mc_retrieval(
 retrieval_id TEXT PRIMARY KEY,
 person_id TEXT NOT NULL,
 session_id TEXT,
 query_sha256 TEXT NOT NULL,
 candidate_count INTEGER NOT NULL,
 selected_json TEXT NOT NULL,
 context_sha256 TEXT NOT NULL,
 created_at TEXT NOT NULL,
 schema TEXT NOT NULL
);
CREATE TABLE f2_tote_anschluesse (
        fund_id       TEXT PRIMARY KEY,   -- hash(kategorie|datei|name), NICHT ueber Zeile
        kategorie     TEXT NOT NULL,      -- A_variable | B_parameter | C_modul | D_db_pfad | E_tabelle
        datei         TEXT NOT NULL,
        zeile         INTEGER,
        name          TEXT NOT NULL,
        beschreibung  TEXT NOT NULL,
        schweregrad   TEXT NOT NULL,      -- hoch | mittel | niedrig
        status        TEXT NOT NULL DEFAULT 'offen',   -- offen | behoben | ignoriert
        erster_fund   TEXT NOT NULL,
        letzter_fund  TEXT NOT NULL,
        treffer_anzahl INTEGER NOT NULL DEFAULT 1,
        schema        TEXT NOT NULL DEFAULT 'F2_TOTE_ANSCHLUESSE/v1');
CREATE TABLE f2_tote_anschluesse_ausnahme (
        ausnahme_id  TEXT PRIMARY KEY,    -- hash(muster)
        muster       TEXT NOT NULL,       -- regex auf 'kategorie:datei:name'
        grund        TEXT NOT NULL,
        angelegt_am  TEXT NOT NULL,
        schema       TEXT NOT NULL DEFAULT 'F2_TOTE_ANSCHLUESSE_AUSNAHME/v1');
CREATE TABLE f2_vorliebe (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    ts            TEXT NOT NULL,
    titel         TEXT NOT NULL,
    video_id      TEXT,
    wunsch        TEXT,
    mit_bild      INTEGER NOT NULL DEFAULT 0,
    sekunden      REAL,
    urteil        INTEGER NOT NULL DEFAULT 0,
    quelle        TEXT,
    frame_id      TEXT,
    schema        TEXT NOT NULL
);
CREATE TABLE f2_welt_art_stat(art TEXT PRIMARY KEY, alpha REAL, beta REAL, ts REAL);
CREATE TABLE f2_welt_schluss(id TEXT PRIMARY KEY, ts REAL, art TEXT, konf REAL, quellen TEXT, text TEXT, daten TEXT, ttl_s REAL,
  autoritaet TEXT DEFAULT 'none', herkunft TEXT, schema TEXT DEFAULT 'welt_schluss/v1');
CREATE TABLE f2_wirkung (
        id         TEXT PRIMARY KEY,
        ts         TEXT NOT NULL,
        handlung   TEXT NOT NULL,
        erwartet   TEXT NOT NULL,
        frist_bis  REAL NOT NULL,
        stand      TEXT NOT NULL,
        geprueft   TEXT,
        beleg      TEXT,
        schema     TEXT NOT NULL, gemeldet INTEGER NOT NULL DEFAULT 0);
CREATE TABLE familiarity_prototype(prototype_id TEXT PRIMARY KEY, visual_entity_id TEXT NOT NULL, label TEXT NOT NULL, tier TEXT NOT NULL, confirm_cheap_count INTEGER NOT NULL DEFAULT 0, confirm_expensive_count INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL, last_confirmed_at REAL, last_expensive_confirmed_at REAL, active INTEGER NOT NULL DEFAULT 1, rollback_of TEXT, rollback_reason TEXT, provenance TEXT NOT NULL);
CREATE TABLE gespraech_erinnerung(id TEXT PRIMARY KEY, ts REAL NOT NULL, subject TEXT NOT NULL, value TEXT NOT NULL, quelle TEXT NOT NULL DEFAULT 'realtime');
CREATE TABLE iapt_runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id TEXT NOT NULL,
        ts REAL NOT NULL,
        persona TEXT NOT NULL,
        turn_n INTEGER NOT NULL,
        frage TEXT, antwort TEXT, dauer_s REAL,
        backend TEXT, git_rev TEXT,
        kategorie TEXT, schweregrad TEXT, notiz TEXT);
CREATE TABLE iapt_sessions (
        run_id TEXT PRIMARY KEY, persona TEXT, ts_start REAL, ts_ende REAL,
        n_zuege INTEGER, identity_score REAL, verdikt TEXT);
CREATE TABLE initiative_episode (
    id TEXT PRIMARY KEY,
    created_at REAL NOT NULL,
    candidate_type TEXT NOT NULL,
    candidate_text TEXT,
    score REAL NOT NULL,
    importance REAL,
    interruptibility REAL,
    chatter_debt REAL,
    decision TEXT NOT NULL CHECK (decision IN ('WAIT','SPEAK','SELF_RESOLVE','DROP')),
    realtime_seconds REAL NOT NULL DEFAULT 0,
    user_feedback TEXT,
    outcome_json TEXT NOT NULL DEFAULT '{}',
    provenance TEXT NOT NULL
, causal_event_id TEXT, voice_event_kind TEXT);
CREATE TABLE perception_head_policy(head_id TEXT PRIMARY KEY, enabled INTEGER NOT NULL, tier TEXT NOT NULL, memory_allowed INTEGER NOT NULL, cost_ms REAL, model TEXT, version TEXT, updated_at REAL NOT NULL, updated_by TEXT NOT NULL, provenance TEXT NOT NULL);
CREATE TABLE perception_head_status(head_id TEXT PRIMARY KEY, last_run_at REAL, last_latency_ms REAL, confidence REAL, status TEXT, reason TEXT, provenance TEXT);
CREATE TABLE phase43_concept (
    id TEXT PRIMARY KEY,
    created_at REAL NOT NULL,
    kind TEXT NOT NULL,
    subject TEXT NOT NULL,
    value TEXT NOT NULL,
    source TEXT NOT NULL,
    sha256 TEXT NOT NULL UNIQUE
);
CREATE TABLE presence_episode (
    id TEXT PRIMARY KEY,
    started_at REAL NOT NULL,
    ended_at REAL,
    user_present_probability REAL,
    at_desk_probability REAL,
    interruptibility_probability REAL,
    visual_state TEXT NOT NULL CHECK (visual_state IN ('OK','DEGRADED','UNKNOWN','OFF')),
    summary_json TEXT NOT NULL DEFAULT '{}',
    provenance TEXT NOT NULL
);
CREATE TABLE raum_aktivitaet(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, session_id TEXT NOT NULL, mensch TEXT, art TEXT NOT NULL, text TEXT NOT NULL, datei TEXT);
CREATE TABLE raum_sicht_cursor(session_id TEXT PRIMARY KEY, last_id INTEGER NOT NULL);
CREATE TABLE reward_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp REAL NOT NULL,
    channel TEXT NOT NULL,
    raw_magnitude REAL NOT NULL,
    habituation REAL NOT NULL,
    predicted_reward REAL NOT NULL,
    rpe REAL NOT NULL,
    phasic_da REAL NOT NULL,
    tonic_da_after REAL NOT NULL,
    source_data TEXT DEFAULT ''
);
CREATE TABLE star_stimmen(id TEXT PRIMARY KEY, name TEXT NOT NULL, rolle TEXT NOT NULL, embedding_json TEXT NOT NULL, angelegt REAL NOT NULL, aktualisiert REAL NOT NULL);
CREATE TABLE star_werkzeugregister(tool_id TEXT PRIMARY KEY, name TEXT NOT NULL, beschreibung TEXT NOT NULL, einstiegspunkt TEXT NOT NULL, tags TEXT NOT NULL, verifiziert_am REAL NOT NULL, verifiziert_wie TEXT NOT NULL, aktiv INTEGER NOT NULL DEFAULT 1);
CREATE TABLE visual_entity(visual_entity_id TEXT PRIMARY KEY, created_at REAL NOT NULL, last_seen_at REAL NOT NULL, current_label TEXT NOT NULL, provenance TEXT NOT NULL);
CREATE TABLE visual_entity_label_history(id TEXT PRIMARY KEY, visual_entity_id TEXT NOT NULL, ts REAL NOT NULL, label TEXT NOT NULL, confidence REAL, reason TEXT NOT NULL, provenance TEXT NOT NULL, FOREIGN KEY(visual_entity_id) REFERENCES visual_entity(visual_entity_id));
CREATE TABLE visual_event (
    id TEXT PRIMARY KEY,
    created_at REAL NOT NULL,
    event_type TEXT NOT NULL,
    observed_json TEXT NOT NULL DEFAULT '{}',
    inferred_json TEXT NOT NULL DEFAULT '{}',
    confidence REAL,
    sensor_quality REAL,
    persisted_because TEXT NOT NULL,
    provenance TEXT NOT NULL
);
CREATE TABLE voice_realtime_kosten_event(id TEXT PRIMARY KEY, zeit REAL NOT NULL, session_uuid TEXT NOT NULL, response_id TEXT, modell TEXT, text_input_tokens INTEGER, text_output_tokens INTEGER, audio_input_tokens INTEGER, audio_output_tokens INTEGER, cached_input_tokens INTEGER, total_tokens INTEGER, geschaetzte_kosten_usd REAL, geschaetzt_unverifiziert INTEGER NOT NULL DEFAULT 1, roh_usage_json TEXT NOT NULL DEFAULT '{}');
CREATE TABLE merge_restore_log(
        id INTEGER PRIMARY KEY AUTOINCREMENT, lauf TEXT NOT NULL, quell_lauf TEXT NOT NULL,
        tabelle TEXT NOT NULL, a_id INTEGER NOT NULL, neue_id INTEGER NOT NULL, ts REAL NOT NULL);
CREATE TABLE f2_grid10_frame (
    frame_id TEXT PRIMARY KEY, entity_id TEXT NOT NULL, installation_id TEXT NOT NULL,
    state_root_id TEXT NOT NULL, runtime_epoch_id TEXT NOT NULL, session_id TEXT NOT NULL,
    turn_event_id TEXT NOT NULL, opened_at TEXT NOT NULL, closed_at TEXT,
    status TEXT NOT NULL CHECK (status IN ('OPEN','CLOSED','FAILED')), schema TEXT NOT NULL,
    cohort TEXT NOT NULL DEFAULT 'ORGANIC', broadcast_winner_cell TEXT, broadcast_value REAL,
    experiment_condition TEXT, state_weight REAL, UNIQUE (runtime_epoch_id, turn_event_id));
CREATE TABLE f2_grid10_cell_state (
    installation_id TEXT NOT NULL,
    logical_cell_id TEXT NOT NULL CHECK (logical_cell_id IN ('G1','G2','G3','G4','G5','G6','G7','G8','G9','G10')),
    state_value REAL NOT NULL DEFAULT 0.0, updated_at TEXT NOT NULL, updated_by_frame_id TEXT,
    won_broadcast_count INTEGER NOT NULL DEFAULT 0, schema TEXT NOT NULL,
    PRIMARY KEY (installation_id, logical_cell_id));
CREATE TABLE f2_grid10_p6d_state (
    condition_key TEXT NOT NULL,
    logical_cell_id TEXT NOT NULL CHECK (logical_cell_id IN ('G1','G2','G3','G4','G5','G6','G7','G8','G9','G10')),
    state_value REAL NOT NULL DEFAULT 0.0, updated_at TEXT NOT NULL, updated_by_frame_id TEXT,
    won_broadcast_count INTEGER NOT NULL DEFAULT 0, schema TEXT NOT NULL,
    PRIMARY KEY (condition_key, logical_cell_id));
CREATE TABLE f2_grid10_cell_observation (
    observation_id TEXT PRIMARY KEY, frame_id TEXT NOT NULL,
    logical_cell_id TEXT NOT NULL CHECK (logical_cell_id IN ('G1','G2','G3','G4','G5','G6','G7','G8','G9','G10')),
    input_digest_sha256 TEXT, output_digest_sha256 TEXT, uptake INTEGER NOT NULL DEFAULT 0,
    reentry_flag INTEGER NOT NULL DEFAULT 0, conflict_flag INTEGER NOT NULL DEFAULT 0,
    timing_ms REAL, cpu_ru_utime_delta_s REAL, rss_delta_kb INTEGER, predecessor_observation_id TEXT,
    schema TEXT NOT NULL, execution_position INTEGER, UNIQUE (frame_id, logical_cell_id));
CREATE TABLE f2_grid10_turn_pointer (
    pointer_id             TEXT PRIMARY KEY,
    installation_id        TEXT NOT NULL,
    state_root_id          TEXT NOT NULL,
    runtime_epoch_id       TEXT NOT NULL,
    session_id             TEXT NOT NULL,
    frame_id               TEXT NOT NULL,
    turn_event_id          TEXT NOT NULL,
    reentry_kind_used      TEXT NOT NULL CHECK (
        reentry_kind_used IN ('previous_frame','previous_epoch','genesis')),
    reentry_evidence_json  TEXT NOT NULL,
    broadcast_winner_cell  TEXT NOT NULL,
    broadcast_value        REAL NOT NULL,
    cell_states_json       TEXT NOT NULL,
    persist_schema         TEXT NOT NULL,
    created_at             TEXT NOT NULL,
    UNIQUE (installation_id, state_root_id)
);
CREATE TABLE f2_grid10_percept_calib (
    installation_id  TEXT NOT NULL,
    art              TEXT NOT NULL CHECK (art IN ('achse','zelle')),
    schluessel       TEXT NOT NULL,
    n                INTEGER NOT NULL,
    mittel           REAL NOT NULL,
    m2               REAL NOT NULL,
    aktualisiert     TEXT NOT NULL,
    schema           TEXT NOT NULL,
    PRIMARY KEY (installation_id, art, schluessel)
);
CREATE TABLE f2_grid10_percept (
    frame_id         TEXT PRIMARY KEY,
    installation_id  TEXT NOT NULL,
    turn_event_id    TEXT NOT NULL,
    ts               TEXT NOT NULL,
    quelle           TEXT NOT NULL CHECK (quelle IN
                     ('perzept','hash_warmlauf','hash_alle_achsen_stumm')),
    achsen_json      TEXT NOT NULL,
    signale_json     TEXT,
    stumme_achsen    TEXT,
    schema           TEXT NOT NULL
);
CREATE TABLE f3_grid_v2x_state(singleton INTEGER PRIMARY KEY CHECK(singleton=1), j TEXT NOT NULL, updated REAL NOT NULL);
CREATE TABLE f3_grid_v2x_log(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, session TEXT, legacy_winner TEXT, v2_winner TEXT, abstain INTEGER, max_score REAL, thresh REAL, signals TEXT);
CREATE TABLE f3_grid_v2x_hist(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, session TEXT, digest TEXT, toks TEXT);
CREATE TABLE f2_antrieb_bus_log(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, modus TEXT NOT NULL, art TEXT NOT NULL, ref TEXT, zeile TEXT NOT NULL, aktion TEXT NOT NULL);
CREATE TABLE f2_denker_pool(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, modus TEXT NOT NULL, aktion TEXT NOT NULL, prompt_len INTEGER, prompt_hash TEXT, verstoesse TEXT, anbieter TEXT, dauer_ms REAL, gedanke_len INTEGER, fehler TEXT);
CREATE TABLE f2_grid10_effect_journal (
    journal_id                  TEXT PRIMARY KEY,
    request_id                  TEXT NOT NULL,
    effect_type                 TEXT NOT NULL,
    schema                      TEXT NOT NULL,
    frame_id                    TEXT,
    turn_event_id                TEXT NOT NULL,
    runtime_epoch_id              TEXT NOT NULL,
    session_id                    TEXT,
    condition_key                  TEXT,
    winner_cell_id                  TEXT NOT NULL,
    broadcast_value                  REAL NOT NULL,
    payload_json                      TEXT,
    gate_policy_id                     TEXT NOT NULL,
    gate_min_broadcast_value            REAL NOT NULL,
    gate_allowed                         INTEGER NOT NULL CHECK (gate_allowed IN (0,1)),
    gate_reason                           TEXT NOT NULL,
    gate_decided_at                        TEXT NOT NULL,
    status                                  TEXT NOT NULL CHECK (status IN ('EXECUTED','DENIED')),
    executed_marker_text                     TEXT,
    executed_at                               TEXT,
    readback_ok                                INTEGER CHECK (readback_ok IN (0,1) OR readback_ok IS NULL),
    readback_row_hash                            TEXT,
    created_at                                    TEXT NOT NULL
);
CREATE TABLE f2_grid10_percept_reset (
                reset_id        TEXT PRIMARY KEY,
                installation_id TEXT NOT NULL,
                alt_schema      TEXT NOT NULL,
                neu_schema      TEXT NOT NULL,
                achsen          TEXT NOT NULL,
                verworfen       INTEGER NOT NULL,
                ts              TEXT NOT NULL
            );
CREATE TABLE f2_grid10_source_ingest (
    ingest_id             TEXT PRIMARY KEY,
    logical_id            TEXT NOT NULL,
    source_sha256         TEXT NOT NULL,
    frame_id              TEXT NOT NULL,
    turn_event_id         TEXT NOT NULL,
    runtime_epoch_id      TEXT NOT NULL,
    session_id            TEXT NOT NULL,
    owner                 TEXT NOT NULL,
    machine_id            TEXT NOT NULL,
    source_scope          TEXT NOT NULL,
    repo                  TEXT,
    repo_ref              TEXT,
    source_path           TEXT NOT NULL,
    compressor            TEXT NOT NULL,
    capsule_sha256        TEXT NOT NULL,
    grid_winner_cell      TEXT NOT NULL,
    grid_broadcast_value  REAL NOT NULL,
    status                TEXT NOT NULL CHECK(status IN ('ADMITTED','UNCHANGED')),
    created_at            TEXT NOT NULL,
    schema                TEXT NOT NULL,
    UNIQUE(logical_id, source_sha256)
);
CREATE TABLE f2_grid10_steuerung (
    steuerung_id    TEXT PRIMARY KEY,
    frame_id        TEXT NOT NULL,
    turn_event_id   TEXT,
    entscheidung    TEXT NOT NULL,
    broadcast_value REAL,
    stellgroesse    TEXT NOT NULL,
    alt_wert        REAL NOT NULL,
    neu_wert        REAL NOT NULL,
    ts              TEXT NOT NULL,
    schema          TEXT NOT NULL
);
CREATE TABLE f2_grid10_sweep_state (
    condition_key TEXT NOT NULL,
    logical_cell_id TEXT NOT NULL CHECK (logical_cell_id IN ('G1','G2','G3','G4','G5','G6','G7','G8','G9','G10')),
    state_value REAL NOT NULL DEFAULT 0.0,
    updated_at TEXT NOT NULL,
    updated_by_frame_id TEXT,
    won_broadcast_count INTEGER NOT NULL DEFAULT 0,
    schema TEXT NOT NULL,
    PRIMARY KEY (condition_key, logical_cell_id)
);
CREATE TABLE f2_grid10_tune_audit ( id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, schluessel TEXT NOT NULL, alt TEXT, neu TEXT, quelle TEXT, session TEXT);
CREATE TABLE f2_koerper_drossel(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, stufe INTEGER NOT NULL, einheit TEXT NOT NULL, aktion TEXT NOT NULL, quota_vorher TEXT, quota_neu TEXT, temp REAL, modus TEXT NOT NULL, offen INTEGER NOT NULL DEFAULT 0, schema TEXT NOT NULL DEFAULT 'F2_KOERPER_DROSSEL/v1');
CREATE TABLE f2_koerper_drossel_stand(singleton INTEGER PRIMARY KEY CHECK(singleton=1), ts REAL NOT NULL, stufe INTEGER NOT NULL DEFAULT 0, seit REAL NOT NULL, ueber_n INTEGER NOT NULL DEFAULT 0, unter_n INTEGER NOT NULL DEFAULT 0, temp_start REAL, ts_start REAL, wirkung TEXT, wirkung_grad REAL, fremd_json TEXT, modus TEXT, schema TEXT NOT NULL DEFAULT 'F2_KOERPER_DROSSEL_STAND/v1');
CREATE TABLE f2_koerper_selbst(singleton INTEGER PRIMARY KEY CHECK(singleton=1), ts REAL NOT NULL, gesundheit REAL, druck REAL, gefahr REAL, regime TEXT NOT NULL, regime_seit REAL, heilbedarf_json TEXT NOT NULL DEFAULT '[]', unbekannt_json TEXT NOT NULL DEFAULT '[]', letzte_wirkung_json TEXT NOT NULL DEFAULT '{}', befund TEXT, modus TEXT, schema TEXT NOT NULL DEFAULT 'F2_KOERPER_SELBST/v1');
CREATE TABLE f2_koerper_stand(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, kanal TEXT NOT NULL, wert REAL, einheit TEXT, stufe TEXT NOT NULL, quelle TEXT, alter_s REAL, detail TEXT);
CREATE TABLE f2_nutzer_signal(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, nutzer TEXT NOT NULL DEFAULT 'gabriel', art TEXT NOT NULL, dimension_hint TEXT, sitzung8 TEXT, kontext_tag TEXT, text_hash TEXT, quelle TEXT NOT NULL DEFAULT 'gefuehl_hook', schema TEXT NOT NULL DEFAULT 'F2_NUTZER_SIGNAL/v1');
CREATE TABLE f2_nutzermodell(nutzer TEXT NOT NULL, dimension TEXT NOT NULL, wert REAL NOT NULL DEFAULT 0, evidenz_n INTEGER NOT NULL DEFAULT 0, evidenz_pos REAL NOT NULL DEFAULT 0, evidenz_neg REAL NOT NULL DEFAULT 0, sitzungen INTEGER NOT NULL DEFAULT 0, zuletzt_ts REAL, halbwertszeit_d REAL NOT NULL DEFAULT 30, status TEXT NOT NULL DEFAULT 'lernend', grundlage TEXT NOT NULL DEFAULT '[]', ignoriere_vor REAL NOT NULL DEFAULT 0, geaendert REAL NOT NULL, schema TEXT NOT NULL DEFAULT 'F2_NUTZERMODELL/v1', PRIMARY KEY(nutzer, dimension));
CREATE TABLE f2_o08b_percept_shadow (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    ts                    TEXT NOT NULL,
    run_id                TEXT,
    session               TEXT,
    prompt_sha256         TEXT NOT NULL,
    prompt_len            INTEGER NOT NULL,
    abstraktionsgrad      REAL,
    valenz                REAL,
    intensitaet           REAL,
    bindung               REAL,
    endgueltigkeit        REAL,
    domaene               TEXT,
    modell_ueberraschung  REAL,
    modell_entropie       REAL,
    modell_streuung       REAL,
    token_n               INTEGER,
    dauer_ms              REAL,
    status                TEXT NOT NULL CHECK (status IN ('ok','teilweise','stumm')),
    grund                 TEXT,
    prev_hash             TEXT NOT NULL,
    row_hash              TEXT NOT NULL
);
CREATE TABLE f2_retina_ent(id TEXT PRIMARY KEY, art TEXT, label TEXT, zelle TEXT, status TEXT, first_ts REAL, last_ts REAL, n_epochen INTEGER,
       n_anw INTEGER, pos_x REAL, pos_y REAL, pos_var REAL, quellen TEXT, ts REAL);
CREATE TABLE f2_retina_geschehen(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, art TEXT, text TEXT, ent_id TEXT, s REAL, n REAL, r REAL, t REAL, f REAL,
       u REAL, score REAL, bits REAL, evid TEXT);
CREATE TABLE f2_retina_hyp(id TEXT PRIMARY KEY, ts REAL, art TEXT, aussage TEXT, status TEXT, unabh TEXT, n_train INTEGER, n_hold INTEGER, hit_hold INTEGER,
       konf REAL, evid TEXT, geaendert REAL);
CREATE TABLE f2_retina_lesung(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, hash TEXT, szene_en TEXT, ueberraschung REAL, entropie REAL, streuung REAL, abstraktionsgrad REAL, valenz REAL, intensitaet REAL, bindung REAL, endgueltigkeit REAL, dauer_ms REAL);
CREATE TABLE f2_retina_meldung(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, art TEXT, text TEXT, score REAL, schwelle_kalibriert INTEGER, modus TEXT,
       gesendet INTEGER DEFAULT 0, geschehen_id INTEGER);
CREATE TABLE f2_retina_obs(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, ent_id TEXT, art TEXT, wert TEXT, konf REAL, quelle TEXT, evid TEXT);
CREATE TABLE f2_retina_rel(id TEXT PRIMARY KEY, a TEXT, rel TEXT, b TEXT, n INTEGER, first_ts REAL, last_ts REAL, status TEXT);
CREATE TABLE f2_retina_zustand(k TEXT PRIMARY KEY, wert TEXT, ts REAL);
CREATE TABLE f2_ton_stand(singleton INTEGER PRIMARY KEY CHECK(singleton=1), ts REAL NOT NULL, regler_json TEXT NOT NULL, regel_ids TEXT NOT NULL, zeile TEXT NOT NULL, aenderung_ts REAL, kandidat_zeile TEXT, kandidat_n INTEGER NOT NULL DEFAULT 0, gesendet_zeile TEXT NOT NULL, gesendet_ts REAL, schatten_zeile TEXT, schatten_ts REAL, kandidat_ts REAL, modus TEXT, schema TEXT NOT NULL DEFAULT 'F2_TON_STAND/v1');
CREATE TABLE f2_vorschlag(id INTEGER PRIMARY KEY AUTOINCREMENT, dedup_key TEXT NOT NULL UNIQUE, regel_id TEXT NOT NULL, prio INTEGER NOT NULL, titel TEXT NOT NULL, text TEXT NOT NULL, befehl_text TEXT, beleg_json TEXT NOT NULL DEFAULT '{}', evidenz_n INTEGER NOT NULL DEFAULT 0, ziel_id TEXT, stufe TEXT NOT NULL DEFAULT 'T1', status TEXT NOT NULL DEFAULT 'neu', erstellt REAL NOT NULL, neu_ts REAL NOT NULL, geaendert REAL NOT NULL, gezeigt_n INTEGER NOT NULL DEFAULT 0, ignoriert_n INTEGER NOT NULL DEFAULT 0, letzte_zeige_ts REAL, schatten_n INTEGER NOT NULL DEFAULT 0, schatten_ts REAL, kandidat_ts REAL, ablehn_n INTEGER NOT NULL DEFAULT 0, ablehn_bis REAL NOT NULL DEFAULT 0, antwort_ts REAL, schema TEXT NOT NULL DEFAULT 'F2_VORSCHLAG/v1');
CREATE TABLE f2_ziel_fuehrung(ziel_id TEXT PRIMARY KEY, rang INTEGER NOT NULL CHECK(rang BETWEEN 1 AND 9), art TEXT NOT NULL, titel TEXT NOT NULL, beschreibung TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'aktiv', quelle TEXT NOT NULL, owner_basis TEXT NOT NULL CHECK(length(trim(owner_basis))>0), invariante INTEGER NOT NULL DEFAULT 0 CHECK(invariante IN (0,1)), erstellt REAL NOT NULL, geaendert REAL NOT NULL, beleg TEXT NOT NULL DEFAULT '', schema TEXT NOT NULL DEFAULT 'F2_ZIEL_FUEHRUNG/v1');
CREATE TABLE organ_cursor(organ_id TEXT NOT NULL, src_table TEXT NOT NULL,
       last_rowid INTEGER NOT NULL DEFAULT 0, last_run TEXT, rows_total INTEGER NOT NULL DEFAULT 0, last_hash TEXT, hash_rowid INTEGER, hash_ts TEXT, src_count INTEGER,
       PRIMARY KEY(organ_id, src_table));
CREATE TABLE organ_event(event_id INTEGER PRIMARY KEY AUTOINCREMENT,
       organ_id TEXT NOT NULL REFERENCES organ_registry(organ_id), src_table TEXT NOT NULL, src_key TEXT NOT NULL,
       kind TEXT NOT NULL DEFAULT 'row_mirror', payload_json TEXT NOT NULL, source_hash TEXT NOT NULL,
       ts TEXT NOT NULL, trust TEXT NOT NULL DEFAULT 'MIRROR', UNIQUE(organ_id, src_table, src_key, source_hash));
CREATE TABLE organ_projection(organ_id TEXT NOT NULL, projection_kind TEXT NOT NULL,
       payload_json TEXT NOT NULL, as_of TEXT NOT NULL, PRIMARY KEY(organ_id, projection_kind));
CREATE TABLE organ_registry(organ_id TEXT PRIMARY KEY, store_path TEXT NOT NULL,
       live INTEGER NOT NULL DEFAULT 0, mode TEXT NOT NULL DEFAULT 'shadow' CHECK(mode IN ('shadow','active')),
       registered_at TEXT NOT NULL, note TEXT);
CREATE TABLE uu_state(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE uu_kind_gewicht(kind TEXT PRIMARY KEY, gewicht REAL NOT NULL, grund TEXT);
CREATE TABLE uu_fts_doc(fts_rowid INTEGER PRIMARY KEY, memory_id TEXT NOT NULL UNIQUE);
CREATE TABLE ent_entitaet(ent_id TEXT PRIMARY KEY, typ TEXT NOT NULL, name TEXT NOT NULL,
        parent_id TEXT REFERENCES ent_entitaet(ent_id), quelle TEXT NOT NULL DEFAULT '', erstellt REAL NOT NULL);
CREATE TABLE ent_alias(alias_norm TEXT NOT NULL, ent_id TEXT NOT NULL REFERENCES ent_entitaet(ent_id),
        alias TEXT NOT NULL, PRIMARY KEY(alias_norm, ent_id));
CREATE TABLE ent_verweis(memory_id TEXT NOT NULL, ent_id TEXT NOT NULL, rolle TEXT NOT NULL,
        konfidenz REAL NOT NULL DEFAULT 1.0, quelle TEXT NOT NULL DEFAULT '', PRIMARY KEY(memory_id, ent_id, rolle));
CREATE TABLE frank_raum_event(id INTEGER PRIMARY KEY, ts REAL, sid TEXT, kanal TEXT, kind TEXT, role TEXT, text TEXT, meta TEXT);
CREATE TABLE frank_raum_summary(sid TEXT PRIMARY KEY, offset_bytes INTEGER, text TEXT, tokens INTEGER, model TEXT, ts REAL, ev_hw INTEGER DEFAULT 0);
CREATE TABLE frank_raum_review(id INTEGER PRIMARY KEY, ts REAL, sid TEXT, cwd TEXT, status TEXT, claimed_by TEXT, claimed_ts REAL,
       task TEXT, result TEXT, files TEXT, verdict TEXT, beleg TEXT, done_ts REAL);
CREATE TABLE aktion_log(id INTEGER PRIMARY KEY AUTOINCREMENT, eid TEXT UNIQUE NOT NULL, ts REAL, day TEXT, sid TEXT, ev TEXT, tool TEXT, ok INTEGER, cwd TEXT, inp TEXT, rh TEXT, rl INTEGER, rs TEXT);
CREATE TABLE aktion_archiv(day TEXT PRIMARY KEY,n INTEGER,raw_len INTEGER,raw_sha256 TEXT,codec TEXT,blob BLOB,created REAL);
CREATE TABLE aktion_tag(day TEXT PRIMARY KEY,n INTEGER,n_fail INTEGER,first_ts REAL,last_ts REAL,tools_json TEXT,n_sid INTEGER);
CREATE TABLE kuratur_log(id INTEGER PRIMARY KEY,ts REAL,day TEXT,step TEXT,detail TEXT);
CREATE TABLE kaltlager(tbl TEXT, part TEXT, n INTEGER, raw_len INTEGER, raw_sha256 TEXT, codec TEXT, cols_json TEXT, schema_sql TEXT, blob BLOB, created REAL, PRIMARY KEY(tbl,part));
CREATE TABLE kaltlager_log(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, tbl TEXT, part TEXT, step TEXT, detail TEXT);
CREATE VIRTUAL TABLE fts_index_artikel USING fts5(titel, text, content='artikel_suchtext', content_rowid='id')
/* fts_index_artikel(titel,text) */;
CREATE TABLE IF NOT EXISTS 'fts_index_artikel_data'(id INTEGER PRIMARY KEY, block BLOB);
CREATE TABLE IF NOT EXISTS 'fts_index_artikel_idx'(segid, term, pgno, PRIMARY KEY(segid, term)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS 'fts_index_artikel_docsize'(id INTEGER PRIMARY KEY, sz BLOB);
CREATE TABLE IF NOT EXISTS 'fts_index_artikel_config'(k PRIMARY KEY, v) WITHOUT ROWID;
CREATE VIRTUAL TABLE fts_index_datei USING fts5(titel, text, content='datei', content_rowid='id')
/* fts_index_datei(titel,text) */;
CREATE TABLE IF NOT EXISTS 'fts_index_datei_data'(id INTEGER PRIMARY KEY, block BLOB);
CREATE TABLE IF NOT EXISTS 'fts_index_datei_idx'(segid, term, pgno, PRIMARY KEY(segid, term)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS 'fts_index_datei_docsize'(id INTEGER PRIMARY KEY, sz BLOB);
CREATE TABLE IF NOT EXISTS 'fts_index_datei_config'(k PRIMARY KEY, v) WITHOUT ROWID;
CREATE VIRTUAL TABLE vp_alias_fts USING fts5(alias_norm, content='vp_alias', content_rowid='alias_id')
/* vp_alias_fts(alias_norm) */;
CREATE TABLE IF NOT EXISTS 'vp_alias_fts_data'(id INTEGER PRIMARY KEY, block BLOB);
CREATE TABLE IF NOT EXISTS 'vp_alias_fts_idx'(segid, term, pgno, PRIMARY KEY(segid, term)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS 'vp_alias_fts_docsize'(id INTEGER PRIMARY KEY, sz BLOB);
CREATE TABLE IF NOT EXISTS 'vp_alias_fts_config'(k PRIMARY KEY, v) WITHOUT ROWID;
CREATE VIRTUAL TABLE vp_datei_fts USING fts5(titel, datei_id UNINDEXED)
/* vp_datei_fts(titel,datei_id) */;
CREATE TABLE IF NOT EXISTS 'vp_datei_fts_data'(id INTEGER PRIMARY KEY, block BLOB);
CREATE TABLE IF NOT EXISTS 'vp_datei_fts_idx'(segid, term, pgno, PRIMARY KEY(segid, term)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS 'vp_datei_fts_content'(id INTEGER PRIMARY KEY, c0, c1);
CREATE TABLE IF NOT EXISTS 'vp_datei_fts_docsize'(id INTEGER PRIMARY KEY, sz BLOB);
CREATE TABLE IF NOT EXISTS 'vp_datei_fts_config'(k PRIMARY KEY, v) WITHOUT ROWID;
CREATE VIRTUAL TABLE vp_dir_fts USING fts5(verzeichnisname, datei_id UNINDEXED)
/* vp_dir_fts(verzeichnisname,datei_id) */;
CREATE TABLE IF NOT EXISTS 'vp_dir_fts_data'(id INTEGER PRIMARY KEY, block BLOB);
CREATE TABLE IF NOT EXISTS 'vp_dir_fts_idx'(segid, term, pgno, PRIMARY KEY(segid, term)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS 'vp_dir_fts_content'(id INTEGER PRIMARY KEY, c0, c1);
CREATE TABLE IF NOT EXISTS 'vp_dir_fts_docsize'(id INTEGER PRIMARY KEY, sz BLOB);
CREATE TABLE IF NOT EXISTS 'vp_dir_fts_config'(k PRIMARY KEY, v) WITHOUT ROWID;
CREATE VIRTUAL TABLE "mem_fts_trunc" USING fts5(subject, text, content='', contentless_delete=1, tokenize='unicode61 remove_diacritics 2')
/* mem_fts_trunc(subject,text) */;
CREATE TABLE IF NOT EXISTS 'mem_fts_trunc_data'(id INTEGER PRIMARY KEY, block BLOB);
CREATE TABLE IF NOT EXISTS 'mem_fts_trunc_idx'(segid, term, pgno, PRIMARY KEY(segid, term)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS 'mem_fts_trunc_docsize'(id INTEGER PRIMARY KEY, sz BLOB, origin INTEGER);
CREATE TABLE IF NOT EXISTS 'mem_fts_trunc_config'(k PRIMARY KEY, v) WITHOUT ROWID;
CREATE VIRTUAL TABLE wiki_fts USING fts5(label, abstract, content='', contentless_delete=1, tokenize='unicode61 remove_diacritics 2')
/* wiki_fts(label,abstract) */;
CREATE TABLE IF NOT EXISTS 'wiki_fts_data'(id INTEGER PRIMARY KEY, block BLOB);
CREATE TABLE IF NOT EXISTS 'wiki_fts_idx'(segid, term, pgno, PRIMARY KEY(segid, term)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS 'wiki_fts_docsize'(id INTEGER PRIMARY KEY, sz BLOB, origin INTEGER);
CREATE TABLE IF NOT EXISTS 'wiki_fts_config'(k PRIMARY KEY, v) WITHOUT ROWID;
CREATE VIRTUAL TABLE wiki_fts_v USING fts5vocab(wiki_fts, 'row')
/* wiki_fts_v(term,doc,cnt) */;
CREATE VIRTUAL TABLE uu_fts USING fts5(subject, value, content='', contentless_delete=1, tokenize='unicode61 remove_diacritics 2')
/* uu_fts(subject,value) */;
CREATE TABLE IF NOT EXISTS 'uu_fts_data'(id INTEGER PRIMARY KEY, block BLOB);
CREATE TABLE IF NOT EXISTS 'uu_fts_idx'(segid, term, pgno, PRIMARY KEY(segid, term)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS 'uu_fts_docsize'(id INTEGER PRIMARY KEY, sz BLOB, origin INTEGER);
CREATE TABLE IF NOT EXISTS 'uu_fts_config'(k PRIMARY KEY, v) WITHOUT ROWID;
CREATE TABLE brain_mcp_call(id integer primary key, ts real not null, channel text, tool text, arg_sha text, arg_len integer, ms integer, ok integer, client text, err text);
CREATE TABLE brain_mcp_inbox(id integer primary key, ts real not null, channel text, text text not null, status text not null default 'neu');
CREATE TABLE brain_mcp_feedback(id integer primary key, ts real, channel text, item text, good integer, note text);
CREATE TABLE kalt_regel(tbl TEXT PRIMARY KEY, seq INTEGER NOT NULL, where_tpl TEXT NOT NULL, keep_days REAL NOT NULL, min_rows INTEGER NOT NULL, gate_tbl TEXT, enabled INTEGER NOT NULL DEFAULT 1, note TEXT);
CREATE TABLE brain_bridge_event (
            event_id TEXT PRIMARY KEY, envelope_sha256 TEXT NOT NULL, project_id TEXT NOT NULL,
            agent_id TEXT NOT NULL, session_id TEXT NOT NULL, client_type TEXT NOT NULL,
            correlation_id TEXT NOT NULL, received_ts TEXT NOT NULL, status TEXT NOT NULL,
            ack_ts TEXT NOT NULL, ts TEXT NOT NULL, kind TEXT NOT NULL, envelope_json TEXT NOT NULL);
CREATE TABLE brain_bridge_session (
            event_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, agent_id TEXT NOT NULL,
            session_id TEXT NOT NULL, ts TEXT NOT NULL, kind TEXT NOT NULL);
CREATE TABLE organ_health(ts TEXT NOT NULL, organ_id TEXT NOT NULL, check_name TEXT NOT NULL, health TEXT NOT NULL, kind TEXT NOT NULL, detail TEXT);
CREATE TABLE organ_heal_log(ts TEXT NOT NULL, organ_id TEXT NOT NULL, action TEXT NOT NULL, before_sha256 TEXT, after_sha256 TEXT, ok INTEGER NOT NULL, detail TEXT);
CREATE TABLE organ_contract_result (
    run_id TEXT, organ_id TEXT, check_name TEXT, ok INTEGER, detail TEXT, rung TEXT, ts TEXT,
    PRIMARY KEY (run_id, organ_id, check_name));
CREATE TABLE omnipool_lauf(ts REAL, json TEXT);
CREATE VIRTUAL TABLE "mem_fts" USING fts5(subject, text, content='', contentless_delete=1, tokenize='unicode61 remove_diacritics 2')
/* mem_fts(subject,text) */;
CREATE TABLE IF NOT EXISTS 'mem_fts_data'(id INTEGER PRIMARY KEY, block BLOB);
CREATE TABLE IF NOT EXISTS 'mem_fts_idx'(segid, term, pgno, PRIMARY KEY(segid, term)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS 'mem_fts_docsize'(id INTEGER PRIMARY KEY, sz BLOB, origin INTEGER);
CREATE TABLE IF NOT EXISTS 'mem_fts_config'(k PRIMARY KEY, v) WITHOUT ROWID;
CREATE TABLE mg_trial (
    trial_id TEXT PRIMARY KEY, hypothesis TEXT, patch_sha256 TEXT, proposer TEXT,
    base_ref TEXT, target_metric TEXT, delta REAL, ci_low REAL, ci_high REAL,
    guards_json TEXT, decision TEXT, reason TEXT, ts REAL
);
CREATE TABLE frank_free_lineage(fork TEXT PRIMARY KEY, parent TEXT, cwd TEXT, ts REAL, backend TEXT);
CREATE TABLE brain_mcp_task(id integer primary key, ts real not null, channel text, client text, text text not null, risk text not null, status text not null, result text, ts_done real, idem text);
CREATE TABLE frank_beziehung (
                user TEXT PRIMARY KEY,
                bond REAL,
                n_pos INTEGER,
                n_neg INTEGER,
                n_total INTEGER,
                first_ts REAL,
                last_ts REAL
            );
CREATE TABLE frank_beziehung_ereignis (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts REAL,
                user TEXT,
                kind TEXT,
                weight REAL,
                bond_before REAL,
                bond_after REAL,
                mood REAL,
                text_hash TEXT,
                source TEXT
            );
CREATE TABLE gh_grid_event(
        event_id text primary key, ts real, source text, kind text, payload text, applied_at real);
CREATE TABLE gh_inbox_applied(memory_id text primary key, applied_at real);
CREATE TABLE rk_claim(id INTEGER PRIMARY KEY AUTOINCREMENT, subject TEXT NOT NULL, predicate TEXT NOT NULL, value TEXT NOT NULL,
  valid_from REAL NOT NULL, valid_to REAL, status TEXT NOT NULL DEFAULT 'active', conf REAL NOT NULL DEFAULT 0.5, created REAL NOT NULL, session TEXT);
CREATE TABLE rk_provenance(id INTEGER PRIMARY KEY AUTOINCREMENT, claim_id INTEGER NOT NULL, source_kind TEXT NOT NULL, source_ref TEXT NOT NULL,
  source_sha TEXT, observed_at REAL NOT NULL, session TEXT);
CREATE TABLE rk_conflict(id INTEGER PRIMARY KEY AUTOINCREMENT, claim_a INTEGER NOT NULL, claim_b INTEGER NOT NULL, detected REAL NOT NULL,
  state TEXT NOT NULL DEFAULT 'open', resolution TEXT, UNIQUE(claim_a, claim_b));
CREATE TABLE rk_novelty(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, session TEXT, kind TEXT NOT NULL, key TEXT NOT NULL,
  surprisal REAL NOT NULL, novelty REAL NOT NULL);
CREATE TABLE rk_fusion(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, subject TEXT NOT NULL, predicate TEXT NOT NULL,
  verdict TEXT NOT NULL, support REAL NOT NULL, against REAL NOT NULL, n_sources INTEGER NOT NULL);
CREATE TABLE rk_receipt(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            schema_version TEXT NOT NULL,
            trace_id TEXT NOT NULL,
            effect_id TEXT NOT NULL UNIQUE,
            owner TEXT NOT NULL,
            machine_id TEXT NOT NULL,
            runtime_epoch TEXT NOT NULL,
            subject TEXT NOT NULL,
            status TEXT NOT NULL,
            evidence_ref TEXT NOT NULL,
            pre_sha256 TEXT,
            post_sha256 TEXT,
            checker TEXT,
            authorized_plan_sha256 TEXT,
            timestamp_utc TEXT NOT NULL
        );
CREATE TABLE rk_goal(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL,
        session TEXT, goal TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open', priority REAL NOT NULL DEFAULT 0.5,
        last_progress REAL, steps INTEGER NOT NULL DEFAULT 0, fail_streak INTEGER NOT NULL DEFAULT 0, closed REAL);
CREATE TABLE raum_claim(id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT NOT NULL, topic TEXT NOT NULL, areas TEXT NOT NULL DEFAULT '[]', status TEXT NOT NULL DEFAULT 'open', since REAL NOT NULL, updated REAL NOT NULL, note TEXT);
CREATE TABLE raum_notiz(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, session_id TEXT NOT NULL, an TEXT, topic TEXT, text TEXT NOT NULL);
CREATE TABLE raum_team_cursor(session_id TEXT PRIMARY KEY, claim_id INTEGER NOT NULL DEFAULT 0, notiz_id INTEGER NOT NULL DEFAULT 0, hand_id INTEGER NOT NULL DEFAULT 0);
CREATE TABLE mg_initiative(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, kind TEXT NOT NULL, key TEXT, verdict TEXT, text TEXT);
CREATE TABLE pool_vorschlaege(hash TEXT PRIMARY KEY, ts REAL, fuer TEXT, faehigkeit TEXT, idee TEXT, schritt TEXT, modell TEXT);
CREATE VIRTUAL TABLE rt_fts USING fts5(subject, value, kind, exp, memory_id UNINDEXED, tokenize='unicode61 remove_diacritics 2', prefix='2 3 4')
/* rt_fts(subject,value,kind,exp,memory_id) */;
CREATE TABLE IF NOT EXISTS 'rt_fts_data'(id INTEGER PRIMARY KEY, block BLOB);
CREATE TABLE IF NOT EXISTS 'rt_fts_idx'(segid, term, pgno, PRIMARY KEY(segid, term)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS 'rt_fts_content'(id INTEGER PRIMARY KEY, c0, c1, c2, c3, c4);
CREATE TABLE IF NOT EXISTS 'rt_fts_docsize'(id INTEGER PRIMARY KEY, sz BLOB);
CREATE TABLE IF NOT EXISTS 'rt_fts_config'(k PRIMARY KEY, v) WITHOUT ROWID;
CREATE TABLE rt_alias(term TEXT, alt TEXT, n INTEGER, weight REAL, status TEXT, ts REAL, src TEXT, PRIMARY KEY(term, alt));
CREATE TABLE rt_eval(id INTEGER PRIMARY KEY, ts REAL, variant TEXT, accepted INTEGER, rows INTEGER, n INTEGER, mrr REAL, hit REAL, empty REAL, p50_us INTEGER, chars REAL, note TEXT);
CREATE TABLE rt_exp(memory_id TEXT PRIMARY KEY, text TEXT NOT NULL, src TEXT, ts REAL);
CREATE TABLE rt_feedback(id INTEGER PRIMARY KEY, ts REAL, log_id INTEGER, memory_id TEXT, signal TEXT);
CREATE TABLE rt_gold(id INTEGER PRIMARY KEY, q TEXT, memory_id TEXT, split TEXT, src TEXT, UNIQUE(q, memory_id));
CREATE TABLE rt_log(id INTEGER PRIMARY KEY, ts REAL, asker TEXT, q TEXT, k INTEGER, hits TEXT, n INTEGER, top REAL, us INTEGER, chars INTEGER, ver INTEGER);
CREATE TABLE rt_param_hist(ver INTEGER PRIMARY KEY, json TEXT NOT NULL, ts REAL, why TEXT);
CREATE VIRTUAL TABLE rt_vocab USING fts5vocab(rt_fts, 'row')
/* rt_vocab(term,doc,cnt) */;
CREATE TABLE twz_raw(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, kind TEXT NOT NULL,
  sha TEXT NOT NULL, payload TEXT NOT NULL);
CREATE TABLE twz_stage(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, raw_id INTEGER NOT NULL,
  sha TEXT NOT NULL, status TEXT NOT NULL, checks TEXT NOT NULL, reason TEXT, confirm_n INTEGER NOT NULL DEFAULT 0);
CREATE TABLE twz_model(id INTEGER PRIMARY KEY AUTOINCREMENT, version INTEGER NOT NULL, ts REAL NOT NULL,
  status TEXT NOT NULL, fingerprint TEXT NOT NULL, parent_version INTEGER, stage_id INTEGER, note TEXT,
  model_json TEXT NOT NULL);
CREATE TABLE twz_event(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, kind TEXT NOT NULL,
  subsystem TEXT, detail TEXT, model_version INTEGER);
CREATE TABLE twz_sim(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, model_version INTEGER,
  params TEXT NOT NULL, fit TEXT);
CREATE TABLE twz_fidelity(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, model_version INTEGER,
  subsystem TEXT NOT NULL, metric TEXT NOT NULL, n INTEGER, twin_mae REAL, baseline_mae REAL, unit TEXT, detail TEXT);
CREATE TABLE twz_state(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, model_version INTEGER,
  state TEXT NOT NULL);
CREATE INDEX architekt_engine_log_ts_idx ON architekt_engine_log(ts);
CREATE INDEX eos_architekt_quittungen_hyp_idx ON eos_architekt_quittungen(hypothese_id, ts);
CREATE INDEX eos_bewertungen_session_idx ON eos_bewertungen(session_id, ts);
CREATE INDEX eos_bug_hypothesen_status_idx ON eos_bug_hypothesen(status, ts);
CREATE INDEX eos_bug_hypothesen_user_idx ON eos_bug_hypothesen(user_id, ts);
CREATE INDEX gw_absicht_ts ON gw_absicht(ts);
CREATE INDEX gw_ausstrahlung_ts ON gw_ausstrahlung(ts);
CREATE INDEX gw_herkunft_ts ON gw_herkunft(ts);
CREATE INDEX idx_arbeitspaket_stand ON entityos_arbeitspaket(stand, erstellt);
CREATE INDEX idx_artikel_art ON artikel(art);
CREATE INDEX idx_artikel_baunotiz_lookup ON artikel(art, von_quelle, datum);
CREATE INDEX idx_artikel_epistemic_class ON artikel(epistemic_class);
CREATE INDEX idx_artikel_logical_id ON artikel(logical_id);
CREATE INDEX idx_artikel_projekt ON artikel(projekt);
CREATE INDEX idx_artikel_quelle ON artikel(quelle);
CREATE INDEX idx_artikel_sphaere ON artikel(sphaere);
CREATE INDEX idx_artikel_status ON artikel(status);
CREATE INDEX idx_artikel_verdichtung_lookup ON artikel(art, von_quelle, datum);
CREATE INDEX idx_asuchtext_blase ON artikel_suchtext(blase);
CREATE INDEX idx_bahn_lauf_art_zeit ON bahn_lauf(art, zeit);
CREATE INDEX idx_bearbeitung_artikel ON bearbeitung(artikel_id);
CREATE INDEX idx_erfolgsmarke_region ON vp_erfolgsmarke(region, ts);
CREATE INDEX idx_fehler_art ON fehler(art);
CREATE INDEX idx_fehler_schwere ON fehler(schwere);
CREATE INDEX idx_folgerung_beleg_fid ON folgerung_beleg(folgerung_id);
CREATE INDEX idx_folgerung_gilt_fuer ON folgerung(gilt_fuer);
CREATE INDEX idx_fundort_blase ON fundort(blase);
CREATE INDEX idx_fundort_datei ON fundort(datei_id);
CREATE INDEX idx_fundort_pruefsumme ON fundort(pruefsumme);
CREATE INDEX idx_grabstein_ziel ON grabstein(was, ziel_id);
CREATE INDEX idx_graph_kante_source_epoch
            ON graph_kante(source_node_id, graph_epoch DESC, weight DESC);
CREATE INDEX idx_graph_kante_target_epoch
            ON graph_kante(target_node_id, graph_epoch DESC, weight DESC);
CREATE INDEX idx_graph_knoten_external
            ON graph_knoten(external_id);
CREATE INDEX idx_graph_knoten_type
            ON graph_knoten(node_type);
CREATE INDEX idx_kante_nach ON kante(nach);
CREATE INDEX idx_kante_von ON kante(von);
CREATE INDEX idx_karte_wegweiser_wort ON vp_karte_wegweiser(wort);
CREATE INDEX idx_kommentar_artikel ON kommentar(artikel_id);
CREATE INDEX idx_kommentar_status ON kommentar(status);
CREATE INDEX idx_memory_artikel ON memory_tabelle(artikel_id);
CREATE INDEX idx_memory_tag ON memory_tabelle(tag);
CREATE INDEX idx_memory_user ON memory_tabelle(user_id);
CREATE INDEX idx_messung_bauteil ON messung(bauteil);
CREATE INDEX idx_messung_einheit ON messung(einheit);
CREATE INDEX idx_messung_zeile ON messung(zeile_hash);
CREATE INDEX idx_om_implikation_artikel ON om_hypothese_implikation(artikel_id);
CREATE INDEX idx_om_mitglied_artikel ON om_projekt_mitglied(artikel_id);
CREATE INDEX idx_om_mitglied_projekt ON om_projekt_mitglied(projekt_id);
CREATE INDEX idx_problem_bauteil ON problem(bauteil);
CREATE INDEX idx_problem_status ON problem(status);
CREATE INDEX idx_problem_zeile_hash ON problem(zeile_hash);
CREATE INDEX idx_retrieval_session_ts ON retrieval_episodes(session_id,ts DESC);
CREATE INDEX idx_taetigkeit_sitzung ON taetigkeit(sitzung);
CREATE INDEX idx_taetigkeit_ziel_pfad ON taetigkeit(ziel_pfad);
CREATE INDEX idx_turn_compressions_turn ON turn_compressions(turn_id, level);
CREATE INDEX idx_turns_session_ord ON turns(session_id, ordinal DESC);
CREATE INDEX idx_vd_aufnahme_strom ON vd_aufnahme(strom, zeit);
CREATE INDEX idx_vd_lauf_strom ON vd_lauf(strom, zeit);
CREATE INDEX idx_vp_alias_df_df ON vp_alias_df(df);
CREATE INDEX idx_vp_weg_guete ON vp_weg(guete DESC);
CREATE INDEX idx_wake_events_ts ON wake_events(ts);
CREATE INDEX idx_weg_ursprung_ziel ON weg(ursprung, ziel_wirt);
CREATE INDEX idx_weg_ziel ON weg(ziel_wirt);
CREATE INDEX idx_wk_aufgabe_art ON wk_aufgabe(art, zustand);
CREATE INDEX idx_wk_aufgabe_wahl ON wk_aufgabe(zustand, wert DESC);
CREATE INDEX ix_kuration_status_noetig ON kuration(status, noetig);
CREATE INDEX ix_schluessel_lauf_zeit ON schluessel_lauf(zeit);
CREATE INDEX ix_taetigkeit_zeit ON taetigkeit(zeit);
CREATE INDEX kb_auftrag_zustand
            ON kb_auftrag(zustand, prozess);
CREATE INDEX kb_buchung_batch
            ON kb_buchung(batch_id);
CREATE INDEX kb_buchung_kz_zeit
            ON kb_buchung(konto, zugang, zeit);
CREATE INDEX kb_warnung_zeit ON kb_warnung(zeit);
CREATE INDEX mv_prestage_turns_routing_idx
    ON mv_prestage_turns(routing_key, epistemik_unbekannt_n);
CREATE INDEX mv_prestage_turns_session_idx
    ON mv_prestage_turns(session_id, created_at);
CREATE INDEX sicht_arbeitsraum_turn ON sicht_arbeitsraum(turn_id);
CREATE INDEX sicht_aufnahme_quelle ON sicht_aufnahme(quelle_id);
CREATE INDEX sicht_aufnahme_turn ON sicht_aufnahme(turn_id);
CREATE INDEX sicht_evidenz_art ON sicht_evidenz(beobachtungsart);
CREATE INDEX sicht_evidenz_aufnahme ON sicht_evidenz(aufnahme_id);
CREATE INDEX sicht_hypothese_aufnahme ON sicht_hypothese(aufnahme_id);
CREATE INDEX sicht_hypothese_offen
  ON sicht_hypothese(abgeloest_von) WHERE abgeloest_von IS NULL;
CREATE INDEX sicht_merkmal_aufnahme ON sicht_merkmal(aufnahme_id);
CREATE INDEX sicht_merkmal_verfahren ON sicht_merkmal(verfahren);
CREATE INDEX sicht_nutzung_turn ON sicht_nutzung(turn_id);
CREATE INDEX sicht_stand_jetzt
  ON sicht_weltobjekt_stand(objekt_id) WHERE gueltig_bis IS NULL;
CREATE INDEX sicht_stand_objekt ON sicht_weltobjekt_stand(objekt_id);
CREATE INDEX sicht_weltobjekt_quelle ON sicht_weltobjekt(quelle_id);
CREATE INDEX sicht_zuordnung_aufnahme ON sicht_zuordnung(aufnahme_id);
CREATE INDEX wm_guss_log_ix1 ON wm_guss_log(ergebnis, zeit);
CREATE INDEX wm_lesart_ix1 ON wm_lesart(artikel_id, gueltig_bis);
CREATE INDEX wm_lesart_ix2 ON wm_lesart(artikel_id, achse, gueltig_bis);
CREATE INDEX wm_lesart_ix3 ON wm_lesart(achse, gueltig_bis);
CREATE INDEX wm_topologie_ix1 ON wm_topologie(von, topologie, gueltig_bis);
CREATE INDEX wm_topologie_ix2 ON wm_topologie(topologie);
CREATE INDEX wm_topologie_ix3 ON wm_topologie(nach, topologie, gueltig_bis);
CREATE INDEX idx_retrieval_sem_session_ts ON retrieval_episodes_semantisch(session_id, ts DESC);
CREATE INDEX voice_approvals_action ON voice_approvals(action_id);
CREATE INDEX perc_memory_ts ON perc_memory(ts);
CREATE INDEX perc_cycle_mem ON perc_cycle(memory_id);
CREATE INDEX immune_anomaly_ts ON immune_anomaly(ts);
CREATE INDEX idx_mem_doc_canon ON mem_doc(canon_id);
CREATE INDEX idx_mem_doc_hash ON mem_doc(content_hash);
CREATE INDEX idx_mem_doc_class_ts ON mem_doc(mem_class, ts DESC);
CREATE INDEX idx_mem_doc_kind_subject ON mem_doc(kind, subject, ts);
CREATE INDEX idx_mem_episode_ts ON mem_episode(ts);
CREATE INDEX idx_mem_episode_hash ON mem_episode(query_hash, ts);
CREATE INDEX idx_mem_feedback_ep ON mem_feedback(episode_id);
CREATE INDEX idx_mem_edge_dst ON mem_edge(dst, etype);
CREATE UNIQUE INDEX ix_wiki_entity_key ON wiki_entity(key);
CREATE INDEX ix_wiki_entity_label ON wiki_entity(label COLLATE NOCASE);
CREATE INDEX ix_wiki_alias_alias ON wiki_alias(alias COLLATE NOCASE);
CREATE INDEX ix_wiki_alias_entity ON wiki_alias(entity_id);
CREATE INDEX ix_wiki_claim_subject ON wiki_claim(subject);
CREATE INDEX ix_wiki_claim_object ON wiki_claim(object_entity);
CREATE INDEX idx_wiki_episode_ts ON wiki_episode(ts);
CREATE INDEX omega_dbw_log_sha ON omega_dbw_log(content_sha, ts);
CREATE INDEX idx_pulse_beat_tick ON pulse_beat(tick);
CREATE INDEX idx_pulse_link_from ON pulse_link(from_ref);
CREATE INDEX idx_pulse_link_to ON pulse_link(to_ref);
CREATE INDEX idx_pulse_link_w ON pulse_link(weight);
CREATE INDEX omega_train_cand_norm ON omega_train_cand(norm_sha);
CREATE INDEX f3_run_ts ON f3_run(ts);
CREATE INDEX omega_wp_goal ON omega_wp_package(goal_id, state);
CREATE INDEX aktion_merke_sid ON aktion_merke(sid, ts);
CREATE INDEX ix_f2_cortex_memory_bridge_cycle_memory ON f2_cortex_memory_bridge_cycle (memory_id);
CREATE INDEX ix_f2_cortex_perception_memory_state_created ON f2_cortex_perception_memory_state (created_at_unix);
CREATE INDEX ix_kskript_aktiv
       ON f2_kognitives_skript(aktiv, art);
CREATE INDEX idx_f2_konversation_ts ON f2_konversation(ts);
CREATE INDEX idx_f2_konversation_purged ON f2_konversation(purged);
CREATE INDEX ix_musse_ts ON f2_musse(ts);
CREATE INDEX ix_ort_was ON f2_ortsverzeichnis(was);
CREATE INDEX ix_f2_titan_mc_context_person
 ON f2_titan_mc_context(person_id,created_at);
CREATE INDEX ix_f2_titan_mc_retrieval_person
 ON f2_titan_mc_retrieval(person_id,created_at);
CREATE INDEX ix_tote_anschluesse_status
       ON f2_tote_anschluesse(status, schweregrad);
CREATE INDEX ix_raum_akt_sid ON raum_aktivitaet(session_id, id);
CREATE INDEX idx_reward_ts ON reward_log(timestamp);
CREATE INDEX idx_reward_channel ON reward_log(channel);
CREATE INDEX merge_restore_log_tab ON merge_restore_log(tabelle, neue_id);
CREATE UNIQUE INDEX merge_restore_log_uniq ON merge_restore_log(quell_lauf, tabelle, a_id);
CREATE INDEX gw_ausstrahlung_art_sess on gw_ausstrahlung(artikel_id, session_id, ts);
CREATE INDEX ix_f2_grid10_frame_epoch ON f2_grid10_frame (runtime_epoch_id);
CREATE INDEX ix_f2_grid10_frame_installation ON f2_grid10_frame (installation_id);
CREATE INDEX ix_f2_grid10_cell_obs_frame ON f2_grid10_cell_observation (frame_id);
CREATE INDEX ix_denker_pool_ts ON f2_denker_pool(ts);
CREATE INDEX ix_f2_grid10_effect_journal_turn ON f2_grid10_effect_journal (turn_event_id);
CREATE INDEX ix_f2_grid10_effect_journal_epoch ON f2_grid10_effect_journal (runtime_epoch_id);
CREATE INDEX ix_f2_grid10_effect_journal_status ON f2_grid10_effect_journal (status);
CREATE INDEX ix_koerper_drossel_ts ON f2_koerper_drossel(ts);
CREATE INDEX ix_koerper_stand_kanal_ts ON f2_koerper_stand(kanal, ts);
CREATE INDEX ix_koerper_stand_ts ON f2_koerper_stand(ts);
CREATE INDEX ix_nutzer_signal_ts ON f2_nutzer_signal(ts);
CREATE INDEX ix_vorschlag_status ON f2_vorschlag(status, prio);
CREATE INDEX ent_verweis_ent ON ent_verweis(ent_id);
CREATE INDEX ent_entitaet_parent ON ent_entitaet(parent_id);
CREATE INDEX ent_entitaet_typ ON ent_entitaet(typ);
CREATE INDEX ent_alias_ent ON ent_alias(ent_id);
CREATE INDEX idx_fre_sid_id ON frank_raum_event(sid, id);
CREATE INDEX idx_fre_ts ON frank_raum_event(ts);
CREATE INDEX idx_fre_kanal ON frank_raum_event(kanal, kind);
CREATE INDEX idx_frr_status ON frank_raum_review(status, id);
CREATE INDEX aktion_day ON aktion_log(day);
CREATE INDEX aktion_ts ON aktion_log(ts);
CREATE INDEX idx_organ_health_key ON organ_health(organ_id, check_name);
CREATE INDEX idx_user_ts ON frank_beziehung_ereignis (user, ts);
CREATE INDEX ix_frank_bez_ev_user ON frank_beziehung_ereignis(user, ts);
CREATE INDEX rk_claim_sp ON rk_claim(subject, predicate);
CREATE INDEX rk_prov_claim ON rk_provenance(claim_id);
CREATE INDEX idx_rk_novelty_kind_key ON rk_novelty(kind, key);
CREATE INDEX idx_rk_novelty_ts ON rk_novelty(ts);
CREATE INDEX idx_rk_goal_status ON rk_goal(status);
CREATE INDEX ix_raum_claim_s ON raum_claim(status, session_id);
CREATE INDEX rt_log_ts ON rt_log(ts);
CREATE VIEW kondensat AS
SELECT
    'messung'        AS kind,
    json_extract(metadaten, '$.bauteil') AS bauteil,
    NULL             AS gilt_fuer,
    NULL             AS folgerung_id,
    id               AS ref_id,
    titel            AS label,
    datum            AS zeit
FROM artikel
WHERE art = 'vorfall'

UNION ALL

SELECT
    'problem_offen'  AS kind,
    bauteil          AS bauteil,
    NULL             AS gilt_fuer,
    NULL             AS folgerung_id,
    id               AS ref_id,
    substr(text, 1, 120) AS label,
    erkannt_am       AS zeit
FROM problem
WHERE status = 'offen'

UNION ALL

SELECT
    'folgerung'      AS kind,
    NULL             AS bauteil,
    gilt_fuer        AS gilt_fuer,
    id               AS folgerung_id,
    CAST(id AS TEXT) AS ref_id,
    substr(aussage, 1, 120) || ' [' || status || ']' AS label,
    zeit             AS zeit
FROM folgerung

UNION ALL

SELECT
    'beleg'          AS kind,
    NULL             AS bauteil,
    f.gilt_fuer      AS gilt_fuer,
    fb.folgerung_id  AS folgerung_id,
    fb.beleg_art || ':' || fb.beleg_id AS ref_id,
    fb.beleg_art     AS label,
    NULL             AS zeit
FROM folgerung_beleg fb
JOIN folgerung f ON f.id = fb.folgerung_id
/* kondensat(kind,bauteil,gilt_fuer,folgerung_id,ref_id,label,zeit) */;
CREATE VIEW messung_kompakt AS
        SELECT
            bauteil AS bauteil,
            was     AS was,
            wert    AS wert,
            einheit AS einheit,
            zeit    AS zeit,
            quelle  AS quelle
        FROM messung
        ORDER BY zeit DESC, bauteil
/* messung_kompakt(bauteil,was,wert,einheit,zeit,quelle) */;
CREATE VIEW mv_prestage_lernbild AS
SELECT
    routing_key,
    CASE WHEN epistemik_unbekannt_n > 0 THEN 1 ELSE 0 END AS hatte_luecke,
    COUNT(*) AS n,
    SUM(COALESCE(self_adapted, 0)) AS n_self_adapted,
    SUM(COALESCE(translation_raw_fallback, 0)) AS n_uebersetzung_ausgefallen,
    SUM(COALESCE(self_reported_gap, 0)) AS n_selbst_gemeldete_luecke,
    SUM(CASE WHEN outcome_ok = 0 THEN 1 ELSE 0 END) AS n_nicht_ok
FROM mv_prestage_turns
WHERE routing_key IS NOT NULL AND routing_key != ''
GROUP BY routing_key, CASE WHEN epistemik_unbekannt_n > 0 THEN 1 ELSE 0 END
/* mv_prestage_lernbild(routing_key,hatte_luecke,n,n_self_adapted,n_uebersetzung_ausgefallen,n_selbst_gemeldete_luecke,n_nicht_ok) */;
CREATE VIEW v_model_style AS SELECT s.canonical_id, s.provider, s.measured, c.params_b, r.rating AS speak_rating, r.ci AS speak_ci, s.best_lever, s.strengths, s.weak_spots, s.fallback_bands, s.c80, s.c50, s.prov
  FROM model_style_summary s LEFT JOIN model_catalog c ON c.canonical_id=s.canonical_id LEFT JOIN model_rating r ON r.canonical_id=s.canonical_id AND r.role='speak'
/* v_model_style(canonical_id,provider,measured,params_b,speak_rating,speak_ci,best_lever,strengths,weak_spots,fallback_bands,c80,c50,prov) */;
CREATE TRIGGER sicht_evidenz_kein_aendern
BEFORE UPDATE ON sicht_evidenz BEGIN
  SELECT RAISE(ABORT, 'sicht_evidenz ist unveraenderlich: eine spaetere Deutung loest eine Hypothese ab, sie schreibt keine Beobachtung um');
END;
CREATE TRIGGER sicht_evidenz_kein_loeschen
BEFORE DELETE ON sicht_evidenz BEGIN
  SELECT RAISE(ABORT, 'sicht_evidenz ist unveraenderlich: was angekommen ist, bleibt');
END;
CREATE TRIGGER mem_doc_origin_immutable BEFORE UPDATE OF origin ON mem_doc WHEN OLD.origin != NEW.origin BEGIN SELECT RAISE(ABORT, 'mem_doc.origin is immutable'); END;
CREATE TRIGGER mem_source_origin_immutable BEFORE UPDATE OF origin ON mem_source WHEN OLD.origin != NEW.origin BEGIN SELECT RAISE(ABORT, 'mem_source.origin is immutable'); END;
CREATE TRIGGER wiki_entity_origin_immutable BEFORE UPDATE OF origin ON wiki_entity WHEN OLD.origin != NEW.origin BEGIN SELECT RAISE(ABORT, 'wiki_entity.origin is immutable'); END;
CREATE TRIGGER wiki_policy_immutable BEFORE UPDATE OF version, params_json, sha256 ON wiki_policy BEGIN SELECT RAISE(ABORT, 'wiki_policy rows are immutable'); END;
CREATE TRIGGER wiki_router_immutable BEFORE UPDATE OF version, params_json, sha256 ON wiki_router BEGIN SELECT RAISE(ABORT, 'wiki_router rows are immutable'); END;
CREATE TRIGGER wiki_episode_append_only BEFORE UPDATE OF ts, origin, mode, policy_version, router_version, arm, propensity, query_hash, features_json, strategies_json, delivered_json ON wiki_episode BEGIN SELECT RAISE(ABORT, 'wiki_episode is append-only'); END;
CREATE TRIGGER mem_doc_origin_ins BEFORE INSERT ON mem_doc WHEN NEW.origin NOT IN (SELECT class FROM mem_origin_class) OR NEW.origin != COALESCE((SELECT origin FROM mem_source WHERE source_id = NEW.source_id), 'interaction') BEGIN SELECT RAISE(ABORT, 'mem_doc.origin must equal its mem_source origin'); END;
CREATE TRIGGER mem_source_origin_ins BEFORE INSERT ON mem_source WHEN NEW.origin NOT IN (SELECT class FROM mem_origin_class) BEGIN SELECT RAISE(ABORT, 'mem_source.origin not in mem_origin_class'); END;
CREATE TRIGGER mem_doc_hypothesis_not_evidence BEFORE INSERT ON mem_doc WHEN NEW.origin = 'hypothesis' AND (NEW.epistemic NOT IN ('HYPOTHESIS','UNKNOWN') OR NEW.verification = 'verified') BEGIN SELECT RAISE(ABORT, 'hypothesis-origin item cannot be MEASURED/DERIVED/verified'); END;
CREATE TRIGGER mem_origin_class_immutable BEFORE UPDATE ON mem_origin_class BEGIN SELECT RAISE(ABORT, 'mem_origin_class rows are immutable'); END;
CREATE TRIGGER mem_origin_class_nodelete BEFORE DELETE ON mem_origin_class BEGIN SELECT RAISE(ABORT, 'mem_origin_class rows are immutable'); END;
CREATE TRIGGER titan_item_slot_ck BEFORE INSERT ON titan_item WHEN NEW.slot NOT IN (SELECT slot FROM titan_organ) BEGIN SELECT RAISE(ABORT, 'titan_item slot not in titan_organ'); END;
CREATE TRIGGER titan_item_origin_ck BEFORE INSERT ON titan_item WHEN NEW.origin NOT IN (SELECT class FROM mem_origin_class) OR NEW.trust NOT IN (SELECT tier FROM mem_trust_tier) BEGIN SELECT RAISE(ABORT, 'titan_item origin/trust not registered'); END;
CREATE TRIGGER titan_item_origin_immutable BEFORE UPDATE OF origin, slot, key ON titan_item WHEN OLD.origin != NEW.origin OR OLD.slot != NEW.slot OR OLD.key != NEW.key BEGIN SELECT RAISE(ABORT, 'titan_item origin/slot/key are immutable'); END;
CREATE TRIGGER titan_item_trust_ceiling BEFORE INSERT ON titan_item WHEN (SELECT rank FROM mem_trust_tier WHERE tier = NEW.trust) > (SELECT t.rank FROM mem_origin_class c JOIN mem_trust_tier t ON t.tier = c.trust_ceiling WHERE c.class = NEW.origin) BEGIN SELECT RAISE(ABORT, 'titan_item trust exceeds the ceiling of its origin class'); END;
CREATE TRIGGER titan_activation_append_only BEFORE UPDATE ON titan_activation BEGIN SELECT RAISE(ABORT, 'titan_activation is append-only'); END;
CREATE TRIGGER io_budget_cap_nonincrease BEFORE UPDATE OF cap_bytes ON io_budget_ledger WHEN NEW.cap_bytes > OLD.cap_bytes BEGIN SELECT RAISE(ABORT, 'io_budget_ledger.cap_bytes may only decrease'); END;
CREATE TRIGGER io_budget_no_rollback BEFORE UPDATE OF bytes_written ON io_budget_ledger WHEN NEW.bytes_written < OLD.bytes_written BEGIN SELECT RAISE(ABORT, 'io_budget_ledger.bytes_written is monotonic within a day'); END;
CREATE TRIGGER io_budget_event_append_only BEFORE UPDATE ON io_budget_event BEGIN SELECT RAISE(ABORT, 'io_budget_event is append-only'); END;
CREATE TRIGGER organ_event_no_update BEFORE UPDATE ON organ_event
       BEGIN SELECT RAISE(ABORT,'append-only'); END;
CREATE TRIGGER organ_event_no_delete BEFORE DELETE ON organ_event
       BEGIN SELECT RAISE(ABORT,'append-only'); END;
CREATE TRIGGER rt_ad AFTER DELETE ON durable_memory BEGIN DELETE FROM rt_fts WHERE rowid = old.rowid; END;
CREATE TRIGGER rt_ai AFTER INSERT ON durable_memory BEGIN
  INSERT INTO rt_fts(rowid, subject, value, kind, exp, memory_id) VALUES (new.rowid, new.subject, new.value, new.kind, COALESCE((SELECT text FROM rt_exp WHERE memory_id = new.memory_id), ''), new.memory_id);
END;
CREATE TRIGGER rt_au AFTER UPDATE OF subject, value, kind ON durable_memory BEGIN
  DELETE FROM rt_fts WHERE rowid = old.rowid;
  INSERT INTO rt_fts(rowid, subject, value, kind, exp, memory_id) VALUES (new.rowid, new.subject, new.value, new.kind, COALESCE((SELECT text FROM rt_exp WHERE memory_id = new.memory_id), ''), new.memory_id);
END;
CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT);
