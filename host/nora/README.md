# Nora (Machine God avatar, host side)

Face: `guest/opt/mgd/assets/face.js` + `face.css` (SVG, black/gray, blood red, no external URL; contract `tests/voice_face_check.py`).
Those two files are in the VM image (served as `/assets/face.js`, `/assets/face.css`).

`nora_helper.py` (user service `nora-helper.service`, 127.0.0.1:8874 only): `GET /nora.html` (the live face page), `GET /state`
(gaze from `pixy-kopf status` pan/tilt numbers only, expression from the twin's last state), `POST /say {text}` (local Piper TTS ->
wav, `wav_sha256` is the hash of the served file, plus a mouth timeline), `GET /wav/<id>.wav`.

Voice: Piper `en_US-lessac-medium` (female, English, local file, copied from the laptop, sha256 5efe09e69902...).
Licence of that voice: NOT verified (no model card on disk; the dataset is the Lessac recordings). Piper itself: GPL-3.0-or-later.
No German female voice exists locally (Thorsten, Pavoque, Karlsson are male): a German Nora needs a licence-checked download.

Not tested: gaze from a real head pose, expression from a live strained machine, any real person in front of the camera,
audible quality (no listening done), `GET /assets/face.css` over HTTP from the running VM.
Deploy: `patch_image.py face.js:/opt/mgd/assets/face.js:0644 face.css:...` (VM down, backup under ~/mgd/backups/patch-*).
