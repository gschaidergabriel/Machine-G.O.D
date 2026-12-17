# Gates: mgd-72h (Pakete A-H). Jedes Kästchen erst mit gemessenem Beleg abhaken.
OWNS: docs/72h/*

- [ ] A: MGD-Beobachtung + Eins-Werden: Bugliste ohne offene hohe Schwere, EINS-WERDEN.md Differenzliste leer/begründet
  CHECK: bash -c 'test -s docs/72h/EINS-WERDEN.md && ! grep -q "OFFEN-HOCH" docs/72h/STATUS.md && echo A_OK'
  EXPECT: A_OK
- [ ] B: GRIDv2 >= +200 % laut vorab festgelegter Metrik, p99 in µs, Modus active
  CHECK: bash -c 'grep -q "GRIDV2_RESULT: PASS" docs/72h/GRIDV2.md && echo B_OK'
  EXPECT: B_OK
- [ ] C: Amygdala+Thalamus active, Selbsttests grün
  CHECK: bash -c 'grep -q "AMY_THAL_RESULT: PASS" docs/72h/AMYGDALA-THALAMUS.md && echo C_OK'
  EXPECT: C_OK
- [ ] D: FAS-GWT 24h Schatten + 4-Bedingungen-Vergleich ausgewertet, Entscheidung belegt
  CHECK: bash -c 'grep -q "FAS_RESULT: DECIDED" docs/72h/FAS-GWT.md && echo D_OK'
  EXPECT: D_OK
- [x] E: 2h-Selbstverbesserungsloop >= 48 h (>=24 Zyklen im Protokoll)
  CHECK: bash -c 'test $(grep -c "^## Zyklus" docs/72h/LOOP.md) -ge 24 && echo E_OK'
  EXPECT: E_OK
- [ ] F: Rust-UI Standard, Soak >= 24 h, 0 Panics
  CHECK: bash -c 'grep -q "UI_RESULT: PASS" docs/72h/RUST-UI.md && echo F_OK'
  EXPECT: F_OK
- [ ] G: alle Pakete laufen, tests/run_all.sh + test_mgd_*.py + cargo test grün
  CHECK: bash -c 'grep -q "ALLTESTS_RESULT: PASS" docs/72h/ALLTESTS.md && echo G_OK'
  EXPECT: G_OK
- [ ] H: DB-Cutover-Nacharbeiten, Platte < 85 %
  CHECK: bash -c 'test $(df --output=pcent / | tail -1 | tr -dc 0-9) -lt 85 && grep -q "H_RESULT: PASS" docs/72h/STATUS.md && echo H_OK'
  EXPECT: H_OK

<!-- 15.12. 00:45 Aufsicht: E erfüllt (39 Zyklen im Gast-Protokoll). Übrige Gates NICHT abgehakt: siehe ABSCHLUSS.md (B PASS_SYNTH_ONLY, C/D/F/G/H teilweise, A teilweise). -->
