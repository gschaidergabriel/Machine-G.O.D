# Gates: BIO-GWT

OWNS: guest/opt/mgd/mgd_bio*.py, guest/opt/mgd/test_mgd_bio*.py, guest/opt/mgd/bio_bench.py, tests/bio_check.sh, docs/BIO_GWT_*.md, GATES-BIO.md

Scope: biologically grounded mechanisms for the GWT/organs, shadow by default, each with unit properties and a pre-registered bench. No consciousness claims.

- [ ] B1: the five unit modules pass their contract tests
  CHECK: bash tests/bio_check.sh
  EXPECT: BIO_UNITS_OK

- [ ] B2: the old GWT suites still pass with the bio switches unset (off-equivalence)
  CHECK: bash -c 'cd guest/opt/mgd && python3 -m pytest -q -p no:cacheprovider test_mgd_gwt.py test_mgd_gwt_router.py test_mgd_gwt_hook.py test_mgd_gwt_immune.py 2>&1 | tail -1 | grep -q "99 passed" && echo OLD_OK'
  EXPECT: OLD_OK

- [ ] B3: bench runs on fixed seeds and reports a verdict for B1..B5
  CHECK: bash -c 'cd guest/opt/mgd && python3 bio_bench.py --quick | python3 -c "import sys,json;d=json.load(sys.stdin);print(\"BENCH_OK\" if all(k in d and d[k][\"verdict\"] in (\"PASS\",\"NULL\",\"HARM\") for k in (\"B1\",\"B2\",\"B3\",\"B4\",\"B5\")) else \"BAD\")"'
  EXPECT: BENCH_OK

- [ ] B4: Store.cycle in shadow mode records a bio block and changes nothing else; off adds nothing
  CHECK: bash -c 'cd guest/opt/mgd && python3 -m pytest -q -p no:cacheprovider test_mgd_bio_wiring.py 2>&1 | tail -1 | grep -q passed && echo WIRING_OK'
  EXPECT: WIRING_OK

- [ ] B5: no key-like strings in the new files
  CHECK: bash -c '! grep -rEn "sk-[A-Za-z0-9_-]{16,}|Bearer [A-Za-z0-9]{20,}" guest/opt/mgd/mgd_bio*.py docs/BIO_GWT_*.md && echo NOSECRET_OK'
  EXPECT: NOSECRET_OK
