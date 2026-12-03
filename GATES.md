# Gates: eca

OWNS: fas/eca.py, experiments/**, tests/**, SPEC_ECA.md

Scope: SHADOW ECA layer over the unchanged FAS interpreter, with persistence, receipts and A/B/C/D experiment.

- [ ] G1: all acceptance checks c1-c8 pass
  CHECK: bash tests/run_all.sh
  EXPECT: ECA_ALL_OK
  EVIDENCE: pending

- [ ] G2: pinned interpreter files unchanged versus baseline commit
  CHECK: git diff --quiet 654f754 -- fas/language.py fas/runtime.py fas/context.py fas/codebook.json && echo PINNED_UNTOUCHED
  EXPECT: PINNED_UNTOUCHED
  EVIDENCE: pending
