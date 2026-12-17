"""Guest half of the one immune entity: JSON over HTTP to the host with a
JSONL spool for when the host is unreachable. Python3 stdlib only."""
import json
import os
import urllib.error
import urllib.request

URL = os.environ.get('MGD_IMMUNE_URL', 'http://10.0.2.100:8869')
SPOOL = os.environ.get('MGD_IMMUNE_SPOOL', '/var/lib/mgd-immune/link-spool.jsonl')
SPOOL_MAX = 500


def _spool_lines(spool):
    try:
        with open(spool) as f:
            return f.read().splitlines()
    except FileNotFoundError:
        return []


def _rewrite_spool(spool, lines):
    parent = os.path.dirname(spool)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(spool, 'w') as f:
        if lines:
            f.write('\n'.join(lines) + '\n')


def send(path, body, url=None, spool=None, timeout=2.0):
    if url is None:
        url = os.environ.get('MGD_IMMUNE_URL', URL)
    if spool is None:
        spool = os.environ.get('MGD_IMMUNE_SPOOL', SPOOL)
    try:
        with urllib.request.urlopen(url + path,
                                    data=json.dumps(body).encode('utf-8'),
                                    timeout=timeout) as resp:
            return json.loads(resp.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        if 400 <= e.code < 500:   # the host refused this body: resending can never work, so it must not block the spool
            return None
        err = e
    except Exception as e:
        err = e
    try:
        lines = _spool_lines(spool)
        lines.append(json.dumps({'path': path, 'body': body}))
        _rewrite_spool(spool, lines[-SPOOL_MAX:])
    except OSError:
        pass   # spool not writable (other user): the report is lost, never the caller
    return None


def flush(url=None, spool=None, timeout=2.0):
    if url is None:
        url = os.environ.get('MGD_IMMUNE_URL', URL)
    if spool is None:
        spool = os.environ.get('MGD_IMMUNE_SPOOL', SPOOL)
    lines = _spool_lines(spool)
    sent = 0
    for line in lines:
        try:
            rec = json.loads(line)
        except Exception:
            break
        try:
            with urllib.request.urlopen(url + rec['path'],
                                        data=json.dumps(rec['body']).encode('utf-8'),
                                        timeout=timeout) as resp:
                resp.read()
        except urllib.error.HTTPError as e:
            if not 400 <= e.code < 500:
                break   # 4xx: drop the poison line, keep going
        except Exception:
            break
        sent += 1
    try:
        _rewrite_spool(spool, lines[sent:])
    except OSError:
        pass
    return sent


def event_for(svc, event, detail=''):
    if event == 'drill':
        return None
    if event == 'restart':
        return {'worker': 'guest-immune',
                'playbook': 'unit:' + svc,
                'outcome': 'fixed' if 'erfolg=True' in detail else 'failed',
                'detail': detail}
    return {'worker': 'guest-immune',
            'playbook': 'unit:' + svc,
            'detail': (event + ' ' + detail).strip()}
