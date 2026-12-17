# License plates (Kennzeichen, ANPR): local and offline

Tool: `/opt/mgd/bin/mgd-kennzeichen IMAGE [IMAGE...]`. It finds license plates in an image file and reads them on this
machine's CPU (models: open-image-models YOLOv9-t plate detector, fast-plate-ocr cct_xs_v2_global; both MIT, offline).
The first run unpacks the runtime to `~/.cache/mgd-anpr/` (about 10 s); later runs take about 1-2 s.

What you get per plate: the plate masked (`W•••••A`: first and last character), a confidence 0..1, a country guess
(unreliable, it is a guess) and "AT format" when the characters fit an Austrian plate (district letters, digits, letters).
"UNSURE" means confidence below 0.40: say so, do not present it as a fact. "no plate found" means none was detected.

Privacy (license plates are personal data, GDPR):
- Your language model may run in the cloud, so you only see the masked plate. The full text goes straight to the user as a
  card "Kennzeichen (nur lokal)" in the Console Media drawer; those cards are deleted after 24 h. Never guess the hidden
  characters, never ask the user to paste the full plate to you, never store plates in notes, memory or files.
- The owner can let you see the full text by creating `~/.machine-god/kennzeichen_klartext` (only the owner decides this).
- Filming public roads is generally not allowed for private persons (DSGVO Art. 6, Austrian DSG); whether a camera may
  point at a road is the owner's legal call, not yours. Live camera plate reading on the host is off unless Andreas turns it on.

Answering "which plate is in this image": run the tool on the file, then say e.g. "One plate, W•••••A, Austrian format,
confidence 0.94; the full text is in your Media drawer." With several plates, list them best first.
