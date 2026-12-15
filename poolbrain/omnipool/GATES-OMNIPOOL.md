# Gates: omnipool-zwang

OWNS: src/omnipool/**

Scope: smallH is the only exit of the omnipool: unified.db context, verified streaming, forced /x chat, proven 429 backoff and AI key verdict, plus a heartbeat that keeps measuring.

- [x] G1: unified.db memory is injected into smallH prompts (hits counter rises on a live call)
  CHECK: python3 /home/immortal369/.local/share/omnipool/tools/herzschlag.py wissen
  EXPECT: OK wissen
  EVIDENCE: automatic-evidence=v1; definition-sha256=6abbe0cd6dc769809d0a9cbf90f7dc8284a3358393256e02031dad6e2b4d0b6b; exit=0; EXPECT=matched; output-sha256=6cde941296011eadefebee70f8978746bdbb3aafef0279f6554f1ca308b616ba; output-bytes=24; shell=/bin/sh; cwd=/home/immortal369/work/omnipool-keyfix; path=a512a57eae6b/18 entries

- [x] G2: streaming requests are answer-checked (tries header present, SSE complete)
  CHECK: python3 /home/immortal369/.local/share/omnipool/tools/herzschlag.py stream
  EXPECT: OK stream
  EVIDENCE: automatic-evidence=v1; definition-sha256=8aa51e73fb5c15f67122e173b576cee739d8fbf62c32bbd113cdd85b34d800c8; exit=0; EXPECT=matched; output-sha256=eb4a3f047b9ee58fc58731986ee50a4c4c6b2c07f116f0d611907dfb5f3f83b9; output-bytes=30; shell=/bin/sh; cwd=/home/immortal369/work/omnipool-keyfix; path=a512a57eae6b/18 entries

- [x] G3: /x/<provider>/chat/completions is forced through smallH
  CHECK: python3 /home/immortal369/.local/share/omnipool/tools/herzschlag.py x
  EXPECT: OK x
  EVIDENCE: automatic-evidence=v1; definition-sha256=c97e166611af67ff4e1a14d74242a1a40fca9a4f6cd14b6ae660ba85a20d5be6; exit=0; EXPECT=matched; output-sha256=c20ab92d79b1fccf4d2a9169bbcad82ca802f503e12c6306ee4f7171e3506a8a; output-bytes=16; shell=/bin/sh; cwd=/home/immortal369/work/omnipool-keyfix; path=a512a57eae6b/18 entries

- [x] G4: a real 429 was seen and absorbed by the key warden
  CHECK: python3 /home/immortal369/.local/share/omnipool/tools/herzschlag.py x429
  EXPECT: OK x429
  EVIDENCE: automatic-evidence=v1; definition-sha256=b7dc6fddb95a2a76e9b118d9f766b9d6d9195195ee8cc2e44f4c75186f1bc93b; exit=0; EXPECT=matched; output-sha256=459de8e6a94e4f07871d13bacc5f40c42a1bba9a43c5044857d9a52a161b1b8f; output-bytes=21; shell=/bin/sh; cwd=/home/immortal369/work/omnipool-keyfix; path=a512a57eae6b/18 entries

- [x] G5: the key-warden AI issued a verdict on real traffic
  CHECK: python3 /home/immortal369/.local/share/omnipool/tools/herzschlag.py verdict
  EXPECT: OK verdict
  EVIDENCE: automatic-evidence=v1; definition-sha256=5ab53f8e53f5adbc5e370399a082c040ce2c73c91a2949947752320a6407b1f7; exit=0; EXPECT=matched; output-sha256=bfdb52f94f4bcd5716011112f6324e182e5f5f5b9730e2f754f51149cda1108c; output-bytes=26; shell=/bin/sh; cwd=/home/immortal369/work/omnipool-keyfix; path=a512a57eae6b/18 entries

- [x] G6: no bypass caller remains
  CHECK: python3 /home/immortal369/.local/share/omnipool/tools/herzschlag.py bypass
  EXPECT: OK bypass
  EVIDENCE: automatic-evidence=v1; definition-sha256=234b6fc30d2e94706cdc568a6a0548697f83e0964c643ef1e5cd7c84769503ea; exit=0; EXPECT=matched; output-sha256=16819ec781dbac4ca68eb62a8e68712f3aa85816e2c31cf8efe1a8326923ff5c; output-bytes=48; shell=/bin/sh; cwd=/home/immortal369/work/omnipool-keyfix; path=a512a57eae6b/18 entries

- [x] G7: the heartbeat timer is active
  CHECK: python3 /home/immortal369/.local/share/omnipool/tools/herzschlag.py timer
  EXPECT: OK timer
  EVIDENCE: automatic-evidence=v1; definition-sha256=aa25243c781a680a3c2f09b5f4a39e5588cc1cc6a5099f38b8dbdb286c802e5c; exit=0; EXPECT=matched; output-sha256=97fe4701f93f92c18cbc8a428914aa162a73e4cc6ea7b58f1ca1613975dfee5c; output-bytes=16; shell=/bin/sh; cwd=/home/immortal369/work/omnipool-keyfix; path=a512a57eae6b/18 entries

- [x] G8: unit tests of the omnipool package are green
  CHECK: cd /home/immortal369/work/omnipool-keyfix/src && OMNIPOOL_HOME=$(mktemp -d) python3 -m pytest -q omnipool/test_smallh_router.py omnipool/test_schluesselwart.py omnipool/test_wiring.py omnipool/test_accept_fix.py omnipool/test_bugfix.py
  EXPECT: passed
  EVIDENCE: automatic-evidence=v1; definition-sha256=1d7b740448611b5cab407812bfeecf159dd040b704c5b711c7da31da5be492c5; exit=0; EXPECT=matched; output-sha256=121dbffa02605c0cea552a759c6a4c0015dcc68aee81da60eecfec1bbd6ac453; output-bytes=110; shell=/bin/sh; cwd=/home/immortal369/work/omnipool-keyfix; path=a512a57eae6b/18 entries
