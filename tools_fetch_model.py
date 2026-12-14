from huggingface_hub import hf_hub_download
import hashlib, os
d = os.path.expanduser("~/.local/share/retina-self/models"); os.makedirs(d, exist_ok=True)
p = hf_hub_download("Wespeaker/wespeaker-voxceleb-resnet34", "voxceleb_resnet34.onnx", local_dir=d)
print(p, os.path.getsize(p), hashlib.sha256(open(p, "rb").read()).hexdigest()[:16])
