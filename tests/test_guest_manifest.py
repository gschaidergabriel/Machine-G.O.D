"""Every guest file must be listed in guest/MANIFEST, or it never reaches the VM image."""
import os

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "guest")


def test_every_guest_file_is_in_manifest():
    listed = {l.split("\t")[0] for l in open(os.path.join(ROOT, "MANIFEST")) if l.strip()}
    missing = []
    for root, dirs, files in os.walk(os.path.join(ROOT, "opt", "mgd")):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for f in files:
            rel = os.path.relpath(os.path.join(root, f), ROOT)
            if not f.startswith("test_") and not f.endswith(".pyc") and rel not in listed:
                missing.append(rel)
    assert not missing, "not in guest/MANIFEST: %s" % missing[:20]
