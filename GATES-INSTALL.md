# Gates: INSTALLABLE (Machine G.O.D. = EntityOS VM + Omni Brain + Machine God, as source AND binary)

OWNS: install.sh, uninstall.sh, INSTALL.md, bin/mgd, image/**, tools/release/**, tests/t_install.sh, poolbrain/**, GATES-INSTALL.md

Scope: on a clean machine (Linux x86_64, Ubuntu/Debian, KVM optional) ONE command installs the VM, the Omni Brain and the
Machine God harness, from the repository checkout (source path) or from release binaries (binary path). No personal data,
no keys, no host-specific paths ship. The user's own data (~/.claude, vault, cookies) is never part of any release asset.

- [ ] G1: no host-specific paths and no secrets anywhere in the tracked files (except tests that assert their absence)
  CHECK: bash -c '! git grep -nIE "/home/(user-c|immortal369|gabriel|andreas)/|sk-[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|gsk_[A-Za-z0-9]{20,}|nvapi-[A-Za-z0-9_-]{20,}" -- . ":!GATES*.md" ":!tests/t_install.sh" && echo CLEAN_PATHS_OK'
  EXPECT: CLEAN_PATHS_OK

- [ ] G2: installer syntax is valid and `--help` and `--check` (prerequisite report, changes nothing) work
  CHECK: bash -c 'bash -n install.sh && bash -n uninstall.sh && bash install.sh --help | grep -q -- "--from-source" && bash install.sh --check >/dev/null; rc=$?; [ $rc -le 1 ] && echo INSTALL_CLI_OK'
  EXPECT: INSTALL_CLI_OK

- [ ] G3: the installer is relocatable: it works with a custom prefix, a custom home dir and custom ports, and takes the asset source from env (MGD_HOME, MGD_ASSETS, MGD_GUI_PORT, MGD_MEM, MGD_RELEASE_BASE)
  CHECK: bash -c 'grep -q MGD_MEM bin/mgd && grep -q MGD_RELEASE_BASE install.sh && grep -q MGD_HOME install.sh && echo RELOCATABLE_OK'
  EXPECT: RELOCATABLE_OK

- [ ] G4: every download is verified against SHA256SUMS before use (a corrupted asset is refused, tested with a tampered file)
  CHECK: bash tests/t_install.sh sha
  EXPECT: SHA_REFUSES_TAMPERED_OK

- [ ] G5: clean-room source install: in an empty HOME the installer builds the VM image rootless from the checkout plus fetched base assets, creates data.img and brain.img, installs the launcher and desktop entry, and `mgd status` runs
  CHECK: bash tests/t_install.sh source
  EXPECT: SOURCE_INSTALL_OK

- [ ] G6: clean-room binary install: in an empty HOME the installer downloads the release assets (system image, kernel, initrd, Omni Brain binary), verifies them, and ends in the same state as G5 without building anything
  CHECK: bash tests/t_install.sh binary
  EXPECT: BINARY_INSTALL_OK

- [ ] G7: release assets contain no personal data: the shipped system image has no /home/mg content from the host, no omni.key, no vault files, no cookie files
  CHECK: bash tests/t_install.sh image-clean
  EXPECT: IMAGE_CLEAN_OK

- [ ] G8: the installed VM boots and answers (MGD_MEM reduced, isolated ports): /health returns vm entityos and the harness version; skipped with an explicit SKIP line only when the host has too little free RAM
  CHECK: bash tests/t_install.sh boot
  EXPECT: BOOT_OK

- [ ] G9: Omni Brain is installable both ways: from source (python3 src launcher / build script) and from the release binary + pyz, SHA256SUMS match, `--version` prints the same version for both
  CHECK: bash tests/t_install.sh omni
  EXPECT: OMNI_INSTALL_OK

- [ ] G10: release exists on GitHub for Machine-G.O.D. with system image, kernel, initrd, SHA256SUMS, and the Omni Brain release carries binary + pyz + SHA256SUMS (read from the real GitHub API)
  CHECK: bash tests/t_install.sh release
  EXPECT: RELEASES_OK

- [ ] G11: INSTALL.md exists, lists prerequisites, both install paths, uninstall, and the honest limits (private repo needs gh login, KVM optional, 4 GiB disk image)
  CHECK: bash -c 'for k in "Prerequisites" "From source" "From binary" "Uninstall" "Limits"; do grep -q "$k" INSTALL.md || exit 1; done; echo INSTALL_DOC_OK'
  EXPECT: INSTALL_DOC_OK

- [ ] G12: the existing acceptance suite still passes (no regression from the portability edits)
  CHECK: bash -c 'n=$(ls tests/t_*.sh | grep -v t_install | wc -l); out=$(env MGD_GUI_PORT=8861 bash tests/run_all.sh 2>&1 | tail -1); [ "$out" = "ALL_T_OK $n" ] && echo SUITE_ALL_OK'
  EXPECT: SUITE_ALL_OK
