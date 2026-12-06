# Gates: BIO-GWT

OWNS: guest/opt/mgd/mgd_bio*.py, guest/opt/mgd/test_mgd_bio*.py, guest/opt/mgd/bio_bench.py, tests/bio_check.sh, docs/BIO_GWT_*.md, GATES-BIO.md

Scope: biologically grounded mechanisms for the GWT/organs, shadow by default, each with unit properties and a pre-registered bench. No consciousness claims.

- [x] B1: the five unit modules pass their contract tests
  CHECK: bash tests/bio_check.sh
  EXPECT: BIO_UNITS_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=d1fdd5829a016231318ba7d3167b22ae386921b93c8e03746946c9ee85855387; exit=0; EXPECT=matched; output-sha256=6cae1921ed95f1e50675994cd4b01b524046bfaa58239382adb7d9c801aacf40; output-bytes=147; shell=/bin/sh; cwd=/home/immortal369/mgd-bio-wt; path=29e613cdba52/17 entries

- [x] B2: the old GWT suites still pass with the bio switches unset (off-equivalence)
  CHECK: bash -c 'cd guest/opt/mgd && python3 -m pytest -q -p no:cacheprovider test_mgd_gwt.py test_mgd_gwt_router.py test_mgd_gwt_hook.py test_mgd_gwt_immune.py 2>&1 | tail -1 | grep -q "99 passed" && echo OLD_OK'
  EXPECT: OLD_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=41ac3adc893d8c6114ba21f377f0a89dca3ddceb9858c711f0033d3443c30d30; exit=0; EXPECT=matched; output-sha256=aa8ffdf84c0c3fd61520605cfad69674240348883db62e51e897eb708a8f639d; output-bytes=7; shell=/bin/sh; cwd=/home/immortal369/mgd-bio-wt; path=29e613cdba52/17 entries

- [x] B3: bench runs on fixed seeds and reports a verdict for B1..B5
  CHECK: bash -c 'cd guest/opt/mgd && python3 bio_bench.py --quick | python3 -c "import sys,json;d=json.load(sys.stdin);print(\"BENCH_OK\" if all(k in d and d[k][\"verdict\"] in (\"PASS\",\"NULL\",\"HARM\") for k in (\"B1\",\"B2\",\"B3\",\"B4\",\"B5\")) else \"BAD\")"'
  EXPECT: BENCH_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=fcb80ba0dbbae78d04da575a2eb02e3b88a5322108bc6fe641e043f2a08510f7; exit=0; EXPECT=matched; output-sha256=8ea9804cd6ceb5fe6d8a2dcc9bbd03254e6532553b2022f616d47463005b7806; output-bytes=9; shell=/bin/sh; cwd=/home/immortal369/mgd-bio-wt; path=29e613cdba52/17 entries

- [x] B4: Store.cycle in shadow mode records a bio block and changes nothing else; off adds nothing
  CHECK: bash -c 'cd guest/opt/mgd && python3 -m pytest -q -p no:cacheprovider test_mgd_bio_wiring.py 2>&1 | tail -1 | grep -q passed && echo WIRING_OK'
  EXPECT: WIRING_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=db372f6019521fab77e57e3b6d5ab5675e2e5afcf3d493fe891b0e2f99632d85; exit=0; EXPECT=matched; output-sha256=1a9c91ebfca66ad04212f757eecbb0b5c424c212486aae6da32c7963368a5fb0; output-bytes=10; shell=/bin/sh; cwd=/home/immortal369/mgd-bio-wt; path=29e613cdba52/17 entries

- [x] B5: no key-like strings in the new files
  CHECK: bash -c '! grep -rEn "sk-[A-Za-z0-9_-]{16,}|Bearer [A-Za-z0-9]{20,}" guest/opt/mgd/mgd_bio*.py docs/BIO_GWT_*.md && echo NOSECRET_OK'
  EXPECT: NOSECRET_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=2379c2bce6324d01f9d8f3752c03191eebf67178b9b00f81477d9a4851ff32b6; exit=0; EXPECT=matched; output-sha256=7100ddf645fa58012f96637a3a19293beba2c57859b9eb226e8b0062b1456b09; output-bytes=12; shell=/bin/sh; cwd=/home/immortal369/mgd-bio-wt; path=29e613cdba52/17 entries

- [x] B6: dream gate unit property holds and B4b result is recorded with a verdict
  CHECK: bash -c 'cd guest/opt/mgd && python3 -m pytest -q -p no:cacheprovider test_mgd_bio_homeo.py 2>&1 | tail -1 | grep -q passed && python3 -c "import json;d=json.load(open(\"../../../docs/BIO_GWT_BENCH.json\"));print(\"B4B_OK\" if d[\"B4b\"][\"verdict\"] in (\"PASS\",\"NULL\",\"HARM\") else \"BAD\")"'
  EXPECT: B4B_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=c7095adefd07ae6d9079c342d2e99f5fb5bc591c6d8b166f9daa81f1cdd18186; exit=0; EXPECT=matched; output-sha256=a626bc9333099b09a2deb7f1944367dadb33f504d1480e301a07fec061ab1e5b; output-bytes=7; shell=/bin/sh; cwd=/home/immortal369/mgd-bio-wt; path=29e613cdba52/17 entries

- [x] B7: appraisal contract tests pass and B7/B7b are recorded with a verdict
  CHECK: bash -c 'cd guest/opt/mgd && python3 -m pytest -q -p no:cacheprovider test_mgd_bio_appraisal.py 2>&1 | tail -1 | grep -q passed && python3 -c "import json;d=json.load(open(\"../../../docs/BIO_GWT_BENCH.json\"));print(\"B7_OK\" if d[\"B7\"][\"verdict\"] in (\"PASS\",\"NULL\",\"HARM\") and d[\"B7b\"][\"verdict\"] in (\"PASS\",\"NULL\",\"HARM\") else \"BAD\")"'
  EXPECT: B7_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=9a5e04705f188582699997fa9187268a8d0a6895840e9418a354202f3421afa7; exit=0; EXPECT=matched; output-sha256=c1b71580ac1d25cc8f002a5ddc64dbaf88c7bd72537ebdf2c41d38fb97ef3476; output-bytes=6; shell=/bin/sh; cwd=/home/immortal369/mgd-bio-wt; path=29e613cdba52/17 entries

- [x] B8: stdp contract tests pass and B8 is recorded with a verdict
  CHECK: bash -c 'cd guest/opt/mgd && python3 -m pytest -q -p no:cacheprovider test_mgd_bio_stdp.py 2>&1 | tail -1 | grep -q passed && python3 -c "import json;d=json.load(open(\"../../../docs/BIO_GWT_BENCH.json\"));print(\"B8_OK\" if d[\"B8\"][\"verdict\"] in (\"PASS\",\"NULL\",\"HARM\") else \"BAD\")"'
  EXPECT: B8_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=6867d876b55d0ecbc0f870e6da73b87068be6ea2b09dfd240813c64ed40b6ee0; exit=0; EXPECT=matched; output-sha256=39f3a598cb3b1ab8a7de96cf5f7b2ce032344d93919a246724677bcc31486504; output-bytes=6; shell=/bin/sh; cwd=/home/immortal369/mgd-bio-wt; path=29e613cdba52/17 entries

- [x] B9: B9 and B10 are recorded with a verdict and the critical-module tests pass
  CHECK: bash -c 'cd guest/opt/mgd && python3 -m pytest -q -p no:cacheprovider test_mgd_bio_critical.py 2>&1 | tail -1 | grep -q passed && python3 -c "import json;d=json.load(open(\"../../../docs/BIO_GWT_BENCH.json\"));print(\"B9_OK\" if all(d[k][\"verdict\"] in (\"PASS\",\"NULL\",\"HARM\") for k in (\"B9\",\"B10\")) else \"BAD\")"'
  EXPECT: B9_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=d7c45b9624645cdc50c0eb211e522d27de5942788dee2d699565db6cb985d2ad; exit=0; EXPECT=matched; output-sha256=242dc57f3c10fb3cb874103e4d2dad1608f867fee5efcfdbb79e8a1affbcf3a0; output-bytes=6; shell=/bin/sh; cwd=/home/immortal369/mgd-bio-wt; path=29e613cdba52/17 entries

- [x] B10: B11 and B12 are recorded with a verdict and their module tests pass
  CHECK: bash -c 'cd guest/opt/mgd && python3 -m pytest -q -p no:cacheprovider test_mgd_bio_resolve.py test_mgd_bio_spontaneous.py 2>&1 | tail -1 | grep -q passed && python3 -c "import json;d=json.load(open(\"../../../docs/BIO_GWT_BENCH.json\"));print(\"B11_OK\" if all(d[k][\"verdict\"] in (\"PASS\",\"NULL\",\"HARM\") for k in (\"B11\",\"B12\")) else \"BAD\")"'
  EXPECT: B11_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=03cdde002f48740b96f1a44caafa6d377bcb9c0e11e0903d0f0cb99f02780ed5; exit=0; EXPECT=matched; output-sha256=4597fd84527795fb7552c9ac8838dd0e628b2aa87eb6a967ae3befaf867d2599; output-bytes=7; shell=/bin/sh; cwd=/home/immortal369/mgd-bio-wt; path=29e613cdba52/17 entries
