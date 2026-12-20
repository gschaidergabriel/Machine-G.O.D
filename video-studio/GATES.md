# Gates: video-studio-v4

OWNS: **

Scope: v4 of the Machine God promo (global workspace, dev-box truth, VPS/Skynet/sorry segment) delivered under 25 MB, plus a local video studio (plan live -> review with the user -> live build -> player) with style presets and consent-gated voice cloning, and a guide of the lessons.

- [x] G1: v4 video on the Desktop, under 25 MB, video and audio length equal, longer than 400 s
  CHECK: python3 tests/gates.py V4
  EXPECT: V4_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=f10d9d5e9f481d3011f84c5d92bd23095cd5be66e4c89964b5463d27ae401033; exit=0; EXPECT=matched; output-sha256=383ea29252ba1a259e915197be341382044997c34cadcff9e067cc482cf1093f; output-bytes=6; shell=/bin/sh; cwd=/home/immortal369/mgd-video/studio; path=a512a57eae6b/18 entries

- [x] G2: scene template has 4 styles, 5 kinds, deterministic seek, no external URLs, valid JS
  CHECK: python3 tests/check_tpl.py
  EXPECT: TPL_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=f63c0ae25d92153568645589cf49cf29d67a49028ae24b92541cba90a163c96b; exit=0; EXPECT=matched; output-sha256=588d1789e3a18e1b2bd1c1bb0859b0647ce5ea7f328fac4e57eccf6d30ac1bac; output-bytes=7; shell=/bin/sh; cwd=/home/immortal369/mgd-video/studio; path=a512a57eae6b/18 entries

- [x] G3: studio service locked without key (401), serves 4 styles with key
  CHECK: python3 tests/gates.py SERVICE
  EXPECT: SERVICE_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=f5ac773bb7745d6eda100101a3399a352d318e4cf81d204065d0bfcfe4078db2; exit=0; EXPECT=matched; output-sha256=bc33ec89e1f0abb429bac95fb493184f53f2b45fce59c623fb1c9fb54966cbb6; output-bytes=11; shell=/bin/sh; cwd=/home/immortal369/mgd-video/studio; path=a512a57eae6b/18 entries

- [x] G4: UI-driven job: an edit made in review reached the build, frames streamed only after approval, output in sync
  CHECK: python3 tests/gates.py E2E
  EXPECT: E2E_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=163b9a7b4ea67fab97e965b4a695af8ca24ac2e68f99165058d9374afe5784d5; exit=0; EXPECT=matched; output-sha256=17bcec81990e29d5cbe0c8cd478cd945c72688099349aa1afc68031cfdcbcd94; output-bytes=7; shell=/bin/sh; cwd=/home/immortal369/mgd-video/studio; path=a512a57eae6b/18 entries

- [x] G5: cloning refused without the consent text; a finished job cannot be rebuilt; consent recorded in the plan
  CHECK: python3 tests/gates.py CONSENT
  EXPECT: CONSENT_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=bd61c6636eeef1633eecee392d9179ee0b1df2f3d25e8ba5e0e00fe4da33d05d; exit=0; EXPECT=matched; output-sha256=b0124fdf01d5e53937798658d9c4fa36523d06e665d56269a5b776336ce54e73; output-bytes=11; shell=/bin/sh; cwd=/home/immortal369/mgd-video/studio; path=a512a57eae6b/18 entries

- [x] G6: a cloned-voice job (Chatterbox installed lazily on first use) built to the end, in sync
  CHECK: python3 tests/gates.py CLONE
  EXPECT: CLONE_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=173b53b55685b1e171cb5f2969b8da1e0122b9b015ad5eaf1b5180adb00068bc; exit=0; EXPECT=matched; output-sha256=501ef92e6a9f1f0f8342906d7e5dcf3cbbbed739ef8967d11eaea292898f86f1; output-bytes=9; shell=/bin/sh; cwd=/home/immortal369/mgd-video/studio; path=a512a57eae6b/18 entries

- [x] G7: video guide covers voiceover, cuts, aesthetics, sound, sync trap, lexicon trap, cloning source
  CHECK: python3 tests/gates.py GUIDE
  EXPECT: GUIDE_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=52f723346764abd7ce6665f8d18f72fd3d2dbc46ce6c570f17a7b23a1ce2f6b7; exit=0; EXPECT=matched; output-sha256=abaa33cc254e419fd1d98957ca854df9043188fc5c0434b73cf8025f6ac956dc; output-bytes=9; shell=/bin/sh; cwd=/home/immortal369/mgd-video/studio; path=a512a57eae6b/18 entries

- [x] G8: studio renamed to Multimedia Studio: new service active, old one off, locked without key, photo/video toggle, drop zone, style chat, YouTube links validated
  CHECK: python3 tests/gates.py MM_UI
  EXPECT: MM_UI_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=1f46df056f3ff4ff8e1455ed2d3db5a3cdb826f7a9d3d35a5e1dcdcc151621d8; exit=0; EXPECT=matched; output-sha256=3549b99bc3be657ffdd6361bf6f55ca67b5b1130a49981b15cbb0d6a7a473833; output-bytes=9; shell=/bin/sh; cwd=/home/immortal369/mgd-video/studio; path=a512a57eae6b/18 entries

- [x] G9: photo job planned by the pool and rendered by FLUX.2 klein: 2 real JPEGs, served by the studio
  CHECK: python3 tests/gates.py MM_PHOTO
  EXPECT: MM_PHOTO_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=c85cf0e251a139271dc33b32b2dbd49c816ab9a8179d723c21fe5369d5a603e5; exit=0; EXPECT=matched; output-sha256=c175f899dda26483dad7ad185b64320abc902109da057ec64da39a0a761507be; output-bytes=12; shell=/bin/sh; cwd=/home/immortal369/mgd-video/studio; path=a512a57eae6b/18 entries

- [x] G10: dropped image and video references read by the local Retina (styles, colours, keyframes) plus FranKenstein's reading from the pool
  CHECK: python3 tests/gates.py MM_REF
  EXPECT: MM_REF_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=8fa4dbbf8008c4ff2c9765b4c6b959e5c40ec023d9e42bad27a16bd068862e1e; exit=0; EXPECT=matched; output-sha256=1689b259aa809504c26c4a4be4b69a2c500f2c3ebee499311a87a5780190b91a; output-bytes=10; shell=/bin/sh; cwd=/home/immortal369/mgd-video/studio; path=a512a57eae6b/18 entries

- [x] G11: style chat produced a style card that was saved and offered in the style list
  CHECK: python3 tests/gates.py MM_CHAT
  EXPECT: MM_CHAT_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=395898d2aecd69cc4df0009d7dbb7992c98835cf528236ef599a0b2da1bbe67f; exit=0; EXPECT=matched; output-sha256=5269c5cc780158bf689c949ba9ab6fa72e1329677569d69be0293bce4ec0bb6e; output-bytes=11; shell=/bin/sh; cwd=/home/immortal369/mgd-video/studio; path=a512a57eae6b/18 entries

- [x] G12: a photo job and a video job planned with style 'match my references': the references reach the planner
  CHECK: python3 tests/gates.py MM_REFPLAN
  EXPECT: MM_REFPLAN_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=9cde4d977a6e247ce4e8a4f22a8f5fe300ead3cbaf0b25d76630522e7479dd5d; exit=0; EXPECT=matched; output-sha256=75f96aefe0347f3858052e09679398ec51c378bf052fee260802a07582014ce7; output-bytes=14; shell=/bin/sh; cwd=/home/immortal369/mgd-video/studio; path=a512a57eae6b/18 entries

- [x] G13: a real YouTube link (user-approved test, 19 s video) is fetched, keyframes read by the Retina, transcript taken, FranKenstein's reading from the pool
  CHECK: python3 tests/gates.py MM_YT
  EXPECT: MM_YT_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=e028b9d1333bad7c96082f348570ff120a0754a78bc26b1afb6ea555ea96cd3a; exit=0; EXPECT=matched; output-sha256=257fe9e971120f64b7c65714fabbab036cdb4d83df0f6bbcbb2e911f34ea5c71; output-bytes=9; shell=/bin/sh; cwd=/home/immortal369/mgd-video/studio; path=a512a57eae6b/18 entries
