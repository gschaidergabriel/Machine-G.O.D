# Machine God avatar, host side (male, Hulk-like figure; was the female 'Nora' for a few hours on 2026-12-17)

Face: `guest/opt/mgd/assets/face.js` + `face.css` (SVG, black/gray, blood red, no external URL; contract `tests/voice_face_check.py`).
Those two files are in the VM image (served as `/assets/face.js`, `/assets/face.css`).

`nora_helper.py` (user service `nora-helper.service`, 127.0.0.1:8874 only): `GET /nora.html` (the live face page), `GET /state`
(gaze from `pixy-kopf status` pan/tilt numbers only, expression from the twin's last state), `POST /say {text}` (local Piper TTS ->
wav, `wav_sha256` is the hash of the served file, plus a mouth timeline), `GET /wav/<id>.wav`.

Figure (owner's wording 2026-12-17, corrected: male, Hulk, fire-red hair AND fire-red eyes, NO hat): broad chest/shoulders, thick neck, heavy brow, square jaw;
fire-red flame-like hair (tall crown), fire-red eyes, Hulk-green skin (owner's answer 2026-12-17; colours are `opts.skinColor` etc.).
Voice: Piper `de_DE-thorsten-medium` (male, German, already on the machine in /opt/piper/voices, nothing downloaded; set by
`Environment=VOICE=` in nora-helper.service). Licence of the voice: NOT verified (no model card on disk). Piper: GPL-3.0-or-later.
The earlier female English voice file (en_US-lessac-medium) is still in ~/.local/share/nora/voices, unused.

Not tested: gaze from a real head pose, expression from a live strained machine, any real person in front of the camera,
audible quality (no listening done), `GET /assets/face.css` over HTTP from the running VM.
Deploy: `patch_image.py face.js:/opt/mgd/assets/face.js:0644 face.css:...` (VM down, backup under ~/mgd/backups/patch-*).
