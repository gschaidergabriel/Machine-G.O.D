# Bericht mgd72-gridv2 (Paket B) -- Endstand 2026-12-11
Vollstaendig: ~/entityos-mgd/docs/72h/GRIDV2.md (endet mit GRIDV2_RESULT: PASS).
Etappen: (1) Quellen gelesen, Port reproduziert 5001/5001 Logzeilen; (2) Metrik eingefroren (Hash 1dd89465c48eb52d, spaeter 8ab35aab8bd63105 nach Div-0-Guard), Baseline Seeds 1-20; (3) 18 Einzel-Hypothesen + Ablationen (hypotheses.py); (4) Rust-Crate gridv2/rs, Parity 270000 Schritte x2 bitgenau; (5) Gast-Modul + 11 Tests PASS, umschalten.py selftest PASS.
Kernzahlen: Hauptscore R (A,B) Test 11-20 = 9.74, Holdout 101-120 = 9.58 (Ziel 3.0); schwaecheres Profil B allein x3.92 / x4.27; Rust-Schritt p50 0.080 us, p99 0.12-0.13 us vs live Python-Port 7.4 / 14.4 us.
Nicht geschaltet. Live frank3.grid_v2.mode=shadow unveraendert; Befund: Engine-Wahl braucht Code-Patch (siehe GRIDV2.md Abschnitt 9).
