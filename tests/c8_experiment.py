import subprocess, sys, hashlib, re
run = lambda: subprocess.run([sys.executable, 'experiments/eca_abcd.py', '--episodes', '120', '--seed', '1'], capture_output=True, text=True, check=True).stdout
a, b = run(), run()
assert hashlib.sha256(a.encode()).hexdigest() == hashlib.sha256(b.encode()).hexdigest(), 'not reproducible'
for v in 'ABCD':
    row = [l for l in a.splitlines() if l.startswith(v + ' ')]
    assert row, 'missing variant ' + v
    for k in ('endogenous', 'quality', 'gain_per_step', 'stable', 'productive', 'redundant'):
        assert re.search(k + r'=-?\d+(\.\d+)?', row[0]), (v, k, row[0])
print('C8 experiment A-D reproducible'); print(a)
