# Desk UI deploy 2026-12-15 (rollback)
Deployed: feat/ui-wow merged into feat/mgd-files (d58f9aa) in this checkout, `~/mgd/desk.on` created, desk server on 8874 (`bin/mgd-desk 8874 8861 <repo>/desk`, pid in ~/mgd/eos/run/desk.pid), `mgd open` now opens the Desk.
Back to the classic GUI: `rm ~/mgd/desk.on`, close the Machine God window, kill the mgd-desk process, `bin/mgd open`.
Back to the old code: `git reset --hard pre-desk-deploy-20261215` on feat/mgd-files (tag = 9c60ac3).
Not deployed: the name backend (/api/name 404 in the VM; the UI copes), no VM image change, nothing pushed.
