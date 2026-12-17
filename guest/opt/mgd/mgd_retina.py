#!/usr/bin/env python3
"""
guest-side Retina connector framework for a VM app. TEXT ONLY, never images.
"""

import os
import json
import re
import hmac
import hashlib
import time
import tempfile
import shutil
from collections import deque
from pathlib import Path
from typing import Callable, Optional


SECRET_PATTERNS = [
    re.compile(r'sk-[A-Za-z0-9]{20,}'),
    re.compile(r'gh[po]_[A-Za-z0-9]{20,}'),
    re.compile(r'nvapi-[A-Za-z0-9_-]{20,}'),
    re.compile(r'AIza[0-9A-Za-z_-]{30,}'),
    re.compile(r'xox[bap]-[A-Za-z0-9-]{10,}'),
    re.compile(r'-----BEGIN [A-Z ]+PRIVATE KEY-----'),
    re.compile(r'(password|passwd|token|secret|api[_-]?key)\s*[:=]\s*\S+', re.IGNORECASE),
]


def _redact(text: str) -> str:
    for pat in SECRET_PATTERNS:
        text = pat.sub('[redacted]', text)
    return text


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Retina:
    def __init__(self, state_dir: str):
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.devices_file = self.state_dir / 'devices.json'
        self.digest_file = self.state_dir / 'digest.jsonl'
        self._devices: dict = {}
        self._buffers: dict[str, deque] = {}
        self._file_offsets: dict[str, int] = {}
        self._self_source_fn: Optional[Callable[[], str]] = None
        self._self_last_run: dict[str, float] = {}
        self._load_devices()

    def _load_devices(self):
        if self.devices_file.exists():
            with open(self.devices_file, 'r') as f:
                self._devices = json.load(f)
        else:
            self._devices = {}
        for dev_id, dev in self._devices.items():
            if dev_id not in self._buffers:
                self._buffers[dev_id] = deque(maxlen=200)
            if dev['kind'] == 'file' and dev_id not in self._file_offsets:
                self._file_offsets[dev_id] = 0

    def _save_devices(self):
        tmp = self.devices_file.with_suffix('.tmp')
        with open(tmp, 'w') as f:
            json.dump(self._devices, f)
        tmp.chmod(0o600)
        tmp.replace(self.devices_file)

    def register(self, name: str, kind: str, opts: Optional[dict] = None) -> tuple[str, str]:
        if kind not in ('push', 'file', 'self'):
            raise ValueError('kind must be push, file, or self')
        if kind == 'file':
            path = (opts or {}).get('path')
            if not path:
                raise ValueError('file kind requires opts.path')
            p = Path(path)
            if not (str(p).startswith('/home/mg') or str(p).startswith('/tmp')):
                raise ValueError('file path must be under /home/mg or /tmp')
        modality = (opts or {}).get('modality', 'other')
        if modality not in ('video', 'audio', 'other'):
            modality = 'other'
        device_id = os.urandom(4).hex()
        plain_token = os.urandom(16).hex()
        token_sha256 = _hash_token(plain_token)
        now = time.time()
        self._devices[device_id] = {
            'id': device_id,
            'name': name,
            'kind': kind,
            'modality': modality,
            'approved': False,
            'enabled': True,
            'token_sha256': token_sha256,
            'created': now,
            'opts': opts or {},
            'rejected': 0,
        }
        self._buffers[device_id] = deque(maxlen=200)
        if kind == 'file':
            self._file_offsets[device_id] = 0
        self._save_devices()
        return device_id, plain_token

    def approve(self, device_id: str):
        if device_id not in self._devices:
            raise KeyError(device_id)
        self._devices[device_id]['approved'] = True
        self._save_devices()

    def revoke(self, device_id: str):
        if device_id not in self._devices:
            raise KeyError(device_id)
        self._devices[device_id]['approved'] = False
        if device_id in self._buffers:
            self._buffers[device_id].clear()
        self._save_devices()

    def remove(self, device_id: str):
        if device_id not in self._devices:
            raise KeyError(device_id)
        del self._devices[device_id]
        self._buffers.pop(device_id, None)
        self._file_offsets.pop(device_id, None)
        self._self_last_run.pop(device_id, None)
        self._save_devices()

    def list_devices(self) -> list[dict]:
        out = []
        for dev in self._devices.values():
            d = {k: v for k, v in dev.items() if k != 'token_sha256'}
            out.append(d)
        return out

    def push(self, device_id: str, token: str, text: str):
        dev = self._devices.get(device_id)
        if not dev:
            raise PermissionError('device not found')
        if not hmac.compare_digest(_hash_token(token), dev['token_sha256']):
            dev['rejected'] = dev.get('rejected', 0) + 1
            self._save_devices()
            raise PermissionError('invalid token')
        if not dev['approved'] or not dev['enabled']:
            dev['rejected'] = dev.get('rejected', 0) + 1
            self._save_devices()
            raise PermissionError('device not approved or not enabled')
        if not isinstance(text, str):
            raise TypeError('text must be str')
        if len(text) > 16000:
            raise ValueError('text too long')
        if '\x00' in text:
            raise ValueError('text contains NUL byte')
        lines = text.splitlines()
        processed = []
        for line in lines:
            if len(line) > 500:
                line = line[:500]
            line = _redact(line)
            processed.append((time.time(), line))
        buf = self._buffers[device_id]
        for item in processed:
            buf.append(item)
        self._save_devices()

    def set_self_source(self, fn: Callable[[], str]):
        self._self_source_fn = fn

    def poll_sources(self):
        now = time.time()
        for dev_id, dev in self._devices.items():
            if not dev['enabled']:
                continue
            kind = dev['kind']
            if kind == 'file':
                path = dev['opts'].get('path')
                if not path:
                    continue
                p = Path(path)
                if not p.exists():
                    continue
                if p.stat().st_size > 5 * 1024 * 1024:
                    continue
                offset = self._file_offsets.get(dev_id, 0)
                try:
                    with open(p, 'r') as f:
                        f.seek(offset)
                        new_data = f.read()
                        self._file_offsets[dev_id] = f.tell()
                except OSError:
                    continue
                if not new_data:
                    continue
                lines = new_data.splitlines()
                processed = []
                for line in lines:
                    if len(line) > 500:
                        line = line[:500]
                    line = _redact(line)
                    processed.append((now, line))
                if dev['approved']:
                    buf = self._buffers[dev_id]
                    for item in processed:
                        buf.append(item)
            elif kind == 'self':
                interval = dev['opts'].get('interval', 30)
                last = self._self_last_run.get(dev_id, 0)
                if now - last < interval:
                    continue
                if not self._self_source_fn:
                    continue
                try:
                    text = self._self_source_fn()
                except Exception:
                    continue
                if not isinstance(text, str):
                    continue
                lines = text.splitlines()
                processed = []
                for line in lines:
                    if len(line) > 500:
                        line = line[:500]
                    line = _redact(line)
                    processed.append((now, line))
                self._self_last_run[dev_id] = now
                if dev['approved']:
                    buf = self._buffers[dev_id]
                    for item in processed:
                        buf.append(item)

    def ask(self, query: str, limit: int = 20) -> list[dict]:
        now = time.time()
        words = [w.lower() for w in query.split() if len(w) >= 3] if query else []
        results = []
        for dev_id, dev in self._devices.items():
            if not dev['approved'] or not dev['enabled']:
                continue
            buf = self._buffers.get(dev_id, deque())
            for ts, line in buf:
                if now - ts > 3600:
                    continue
                if words:
                    line_lower = line.lower()
                    score = sum(1 for w in words if w in line_lower)
                    if score == 0:
                        continue
                else:
                    score = 0
                results.append((score, -ts, dev_id, dev['name'], now - ts, line))
        results.sort(reverse=True)
        out = []
        for score, neg_ts, dev_id, name, age, line in results[:limit]:
            out.append({'device': dev_id, 'name': name, 'age_s': round(age, 1), 'line': line, 'modality': (self._devices.get(dev_id) or {}).get('modality', 'other')})
        return out

    def recent(self, max_age_s: float = 3600.0, limit: int = 400) -> list[dict]:
        """NEWEST lines first (ask() lists the oldest of the hour first and cuts there, so a busy feed would hide the present): approved and enabled devices only.
        -> [{'ts','age_s','device','name','modality','line'}]. Used by Okulus to take the latest line per source (feed format: docs/umzug/vorstufen.md)."""
        now = time.time()
        out = []
        for dev_id, dev in self._devices.items():
            if not dev['approved'] or not dev['enabled']:
                continue
            for ts, line in self._buffers.get(dev_id, deque()):
                if 0 <= now - ts <= max_age_s:
                    out.append({'ts': ts, 'age_s': round(now - ts, 1), 'device': dev_id, 'name': dev['name'], 'modality': dev.get('modality', 'other'), 'line': line})
        out.sort(key=lambda x: -x['ts'])
        return out[:limit]

    def maybe_digest(self, now: Optional[float] = None):
        if now is None:
            now = time.time()
        if not hasattr(self, '_last_digest'):
            self._last_digest = 0
        if now - self._last_digest < 600:
            return
        self._last_digest = now
        per_device = {}
        for dev_id, dev in self._devices.items():
            if not dev['approved'] or dev.get('name') == 'host-inhalt':      # the content track's excerpts are never written to disk (not even as top terms)
                continue
            buf = self._buffers.get(dev_id, deque())
            window_lines = [line for ts, line in buf if now - ts <= 3600]
            terms = {}
            for line in window_lines:
                for word in re.findall(r'\b\w{4,}\b', line.lower()):
                    terms[word] = terms.get(word, 0) + 1
            top = sorted(terms.items(), key=lambda x: -x[1])[:8]
            per_device[dev_id] = {
                'lines_in_window': len(window_lines),
                'rejected': dev.get('rejected', 0),
                'top_terms': [{'term': t, 'count': c} for t, c in top],
            }
        record = {'ts': now, 'devices': per_device}
        with open(self.digest_file, 'a') as f:
            f.write(json.dumps(record) + '\n')

    def status(self) -> dict:
        total_lines = sum(len(b) for b in self._buffers.values())
        approved = sum(1 for d in self._devices.values() if d['approved'])
        return {
            'devices': len(self._devices),
            'approved': approved,
            'lines_in_ram': total_lines,
            'digest_file': str(self.digest_file),
        }


if __name__ == '__main__':
    import sys
    test_dir = os.environ.get('MGD_RETINA_DIR')
    if not test_dir:
        test_dir = tempfile.mkdtemp(prefix='mgd_retina_test_')
        cleanup = True
    else:
        cleanup = False
    try:
        r = Retina(test_dir)
        # register
        did, token = r.register('test-push', 'push')
        assert len(did) == 8
        assert len(token) == 32
        # list
        devs = r.list_devices()
        assert len(devs) == 1
        assert 'token_sha256' not in devs[0]
        # approve
        r.approve(did)
        devs = r.list_devices()
        assert devs[0]['approved'] is True
        # push
        r.push(did, token, 'hello world\nsecret line with password=abc123')
        # ask
        res = r.ask('hello')
        assert len(res) == 1
        assert 'hello world' in res[0]['line']
        res = r.ask('secret')
        assert len(res) == 1
        assert '[redacted]' in res[0]['line']
        # reject wrong token
        try:
            r.push(did, 'wrong', 'x')
            assert False
        except PermissionError:
            pass
        # revoke clears buffer
        r.revoke(did)
        res = r.ask('hello')
        assert len(res) == 0
        r.approve(did)
        # file kind
        fpath = Path(test_dir) / 'source.txt'
        fpath.write_text('line1\nline2\n')
        did2, _ = r.register('test-file', 'file', {'path': str(fpath)})
        r.approve(did2)
        r.poll_sources()
        res = r.ask('line1')
        assert len(res) == 1
        # append more
        fpath.write_text('line1\nline2\nline3\n')
        r.poll_sources()
        res = r.ask('')
        assert any('line3' in x['line'] for x in res)
        # self kind
        did3, _ = r.register('test-self', 'self', {'interval': 1})
        r.approve(did3)
        counter = {'n': 0}
        def src():
            counter['n'] += 1
            return f'self-{counter["n"]}'
        r.set_self_source(src)
        r.poll_sources()
        res = r.ask('self-1')
        assert len(res) == 1
        time.sleep(1.1)
        r.poll_sources()
        res = r.ask('self-2')
        assert len(res) == 1
        # digest
        r.maybe_digest(now=time.time() + 601)
        assert r.digest_file.exists()
        lines = r.digest_file.read_text().strip().splitlines()
        assert len(lines) == 1
        dig = json.loads(lines[0])
        assert 'devices' in dig
        # status
        st = r.status()
        assert st['devices'] == 3
        assert st['approved'] == 3
        assert st['lines_in_ram'] > 0
        # remove
        r.remove(did)
        assert len(r.list_devices()) == 2
        print('RETINA_SELFTEST_OK')
    finally:
        if cleanup:
            shutil.rmtree(test_dir, ignore_errors=True)