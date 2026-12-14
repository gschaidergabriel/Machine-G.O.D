# Files: create, convert, view, edit (Machine God)

Machine God makes files on the owner's computer through a host bridge, never inside the VM.

- Bridge: `sync/mgd_files.py serve 8868` (started by `bin/mgd up`, guest reaches it at `10.0.2.100:8868`).
- Guest client: `/opt/mgd/bin/mgd-file create|convert|exists|reveal|open`. Every run ends with one JSON line `{ok,path,bytes,sha256,verified,...}`.
- Engines (rootless, headless, `~/mgd/engines`): LibreOffice, pandoc, ImageMagick, plus host ffmpeg/PIL/poppler.
- It asks where to save (folder dialog) unless the owner already named a folder.

## Honesty
- `ok:true` only after the output was reopened and checked (magic bytes, text, image, duration, zip main part).
- A failure returns rc != 0, `ok:false`, a reason, and leaves no fake file.
- Stop hook `/opt/mgd/mgd_claimguard.py` blocks "done/saved" claims about a path that does not exist.

## Cards and viewer
- Console: a path in the output that really exists becomes a small card (thumbnail, name, size) at the bottom right of the console.
- Click: opens the viewer in a browser tab: editor (text, docx, xlsx/csv grid), preview (pdf, image, audio, video), a chat sidebar, Save, Save as..., Show in folder.
- Saves keep the previous version in `<folder>/.mgd-versions/`.

## Switches
- `MGD_FILES_PORT` (default 8868), `MGD_FILES_URL` (guest), `MGD_DESKTOP` (default save folder), `MGD_REVEAL_CMD`.
- Claim guard off: `touch ~/.mgd/claimguard.off` in the guest or `MGD_CLAIMGUARD_OFF=1`.

## Rollback
Remove the `files_up`/`files_down` lines and the `8868` guestfwd from `bin/mgd`, the three `mgd-file`/`mgd_claimguard`/`mgd_filecards` lines from `guest/MANIFEST`, and the claim-guard hook line in `sync/mgd_sync.py`. A VM restart (`tools/deploy-gui.sh`) is needed for any change to reach the guest.

## Tests
`python3 -m pytest tests/test_mgd_files.py` (no VM). Not covered without the VM: the real folder dialog, the real file manager, the card tray inside the xterm console.
