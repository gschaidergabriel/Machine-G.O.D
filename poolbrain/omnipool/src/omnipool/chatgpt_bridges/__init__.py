from ._error import BridgeError
from . import codex
from . import box

def status() -> dict:
    return {
        "codex": codex.status(),
        "box": box.status()
    }

BRIDGES = {"codex": codex, "box": box}