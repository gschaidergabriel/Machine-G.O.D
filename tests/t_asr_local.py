#!/usr/bin/env python3
"""Test LocalSession protocol: length-framed round-trip, dead-process restart, timeout."""
import asyncio, json, os, sys, subprocess, tempfile, struct
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

os.environ["RETINA_SELF_ASR_PY"] = sys.executable

FAKE_PROC = os.path.join(os.path.dirname(__file__), "fake_asr_proc.py")
os.environ["RETINA_SELF_ASR_PROC"] = FAKE_PROC

FAKE_PROC_CONTENT = '''#!/usr/bin/env python3
import sys, json, struct
while True:
    hdr = sys.stdin.buffer.read(4)
    if not hdr: break
    length = struct.unpack("<I", hdr)[0]
    data = sys.stdin.buffer.read(length)
    print(json.dumps({"text": "hallo", "lang": "de", "conf": 0.9, "dur_ms": 1}), flush=True)
'''

async def run_tests():
    with open(FAKE_PROC, "w") as f:
        f.write(FAKE_PROC_CONTENT)
    os.chmod(FAKE_PROC, 0o755)

    from rself.asr_local import LocalSession

    print("Test 1: round-trip protocol")
    sess = LocalSession()
    await sess.open()
    pcm = np.zeros(16000, dtype=np.float32)
    result = await sess.transcribe(pcm, timeout=5)
    assert result == {"text": "hallo", "lang": "de", "conf": 0.9, "dur_ms": 1}, f"got {result}"
    await sess.close()
    print("  OK")

    print("Test 2: dead-process restart")
    sess = LocalSession()
    await sess.open()
    pcm = np.zeros(16000, dtype=np.float32)
    result = await sess.transcribe(pcm, timeout=5)
    assert result == {"text": "hallo", "lang": "de", "conf": 0.9, "dur_ms": 1}, f"got {result}"
    sess.proc.kill()
    sess.proc.wait()
    result = await sess.transcribe(pcm, timeout=5)
    assert result == {"text": "hallo", "lang": "de", "conf": 0.9, "dur_ms": 1}, f"got {result} after restart"
    await sess.close()
    print("  OK")

    print("Test 3: timeout handling")
    SLOW_PROC = os.path.join(os.path.dirname(__file__), "slow_asr_proc.py")
    with open(SLOW_PROC, "w") as f:
        f.write('''#!/usr/bin/env python3
import sys, time
sys.stdin.buffer.read(4)
time.sleep(10)
''')
    os.chmod(SLOW_PROC, 0o755)
    os.environ["RETINA_SELF_ASR_PROC"] = SLOW_PROC

    sess = LocalSession()
    await sess.open()
    pcm = np.zeros(16000, dtype=np.float32)
    try:
        await sess.transcribe(pcm, timeout=0.1)
        assert False, "should have timed out"
    except asyncio.TimeoutError:
        pass
    await sess.close()
    print("  OK")

    os.unlink(FAKE_PROC)
    os.unlink(SLOW_PROC)
    print("ASRLOCAL_OK")

if __name__ == "__main__":
    asyncio.run(run_tests())
