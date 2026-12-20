import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from mgd_tube_vlc import Vlc


FAKE_VLC_SCRIPT = '''#!/usr/bin/env python3
import socket
import sys
import threading
import time

rc_port = None
log_file = None
ready_file = None
for i, arg in enumerate(sys.argv):
    if arg == '--rc-host' and i + 1 < len(sys.argv):
        rc_port = int(sys.argv[i + 1].split(':')[-1])
    if arg == '--fake-log' and i + 1 < len(sys.argv):
        log_file = sys.argv[i + 1]
    if arg == '--fake-ready' and i + 1 < len(sys.argv):
        ready_file = sys.argv[i + 1]

if not rc_port or not log_file or not ready_file:
    sys.exit(1)

# Create commands.log at startup (append mode to preserve prior commands from earlier play() calls)
with open(log_file, 'a') as f:
    pass

sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
sock.bind(('127.0.0.1', rc_port))
sock.listen(5)

# Signal ready
with open(ready_file, 'w') as f:
    f.write('ready')

running = True

def handle_conn(conn):
    global running
    with conn:
        while running:
            try:
                conn.settimeout(0.5)
                data = conn.recv(4096).decode().strip()
                if not data:
                    break
                with open(log_file, 'a') as f:
                    f.write(data + '\\n')
                # Reply ok to each command
                conn.sendall(b'ok\\n')
                if data == 'quit':
                    running = False
                    break
            except socket.timeout:
                continue
            except (ConnectionResetError, BrokenPipeError, OSError):
                break

def run():
    global running
    while running:
        try:
            sock.settimeout(0.5)
            conn, _ = sock.accept()
            threading.Thread(target=handle_conn, args=(conn,), daemon=True).start()
        except socket.timeout:
            continue
        except OSError:
            break

threading.Thread(target=run, daemon=True).start()
while running:
    time.sleep(0.1)
'''


@pytest.fixture
def temp_dir():
    with tempfile.TemporaryDirectory() as d:
        yield Path(d)


@pytest.fixture
def fake_binary(temp_dir):
    log_file = temp_dir / 'commands.log'
    ready_file = temp_dir / 'ready.txt'
    binary = temp_dir / 'fake_cvlc'
    binary.write_text(FAKE_VLC_SCRIPT)
    binary.chmod(0o755)
    yield str(binary), log_file, ready_file


def wait_ready(ready_file, timeout=5):
    start = time.time()
    while time.time() - start < timeout:
        if ready_file.exists():
            return True
        time.sleep(0.05)
    return False


def test_play_valid_urls(fake_binary, temp_dir):
    binary, log_file, ready_file = fake_binary
    vlc = Vlc(binary=binary, state_dir=temp_dir)
    for url in ['http://example.com/video.mp4', 'https://example.com/video.mp4',
                'rtmp://example.com/live', 'rtsp://example.com/stream',
                'udp://239.0.0.1:1234', 'tcp://example.com:8080']:
        ready_file.unlink(missing_ok=True)
        result = vlc.play(url, extra_args=['--fake-log', str(log_file), '--fake-ready', str(ready_file)])
        assert wait_ready(ready_file)
        assert 'pid' in result and 'port' in result
        assert result['pid'] > 0
        vlc.stop()


def test_play_invalid_url(fake_binary, temp_dir):
    binary, _, _ = fake_binary
    vlc = Vlc(binary=binary, state_dir=temp_dir)
    with pytest.raises(ValueError):
        vlc.play('ftp://example.com/video.mp4')
    with pytest.raises(ValueError):
        vlc.play('file:///tmp/video.mp4')


def test_play_stops_previous(fake_binary, temp_dir):
    binary, log_file, ready_file = fake_binary
    vlc = Vlc(binary=binary, state_dir=temp_dir)
    ready_file.unlink(missing_ok=True)
    vlc.play('http://example.com/1.mp4', extra_args=['--fake-log', str(log_file), '--fake-ready', str(ready_file)])
    assert wait_ready(ready_file)
    time.sleep(0.2)
    ready_file.unlink(missing_ok=True)
    vlc.play('http://example.com/2.mp4', extra_args=['--fake-log', str(log_file), '--fake-ready', str(ready_file)])
    assert wait_ready(ready_file)
    time.sleep(0.2)
    cmds = log_file.read_text().strip().split('\n')
    assert 'quit' in cmds or 'stop' in cmds
    vlc.stop()


def test_ctl_commands(fake_binary, temp_dir):
    binary, log_file, ready_file = fake_binary
    vlc = Vlc(binary=binary, state_dir=temp_dir)
    ready_file.unlink(missing_ok=True)
    vlc.play('http://example.com/video.mp4', extra_args=['--fake-log', str(log_file), '--fake-ready', str(ready_file)])
    assert wait_ready(ready_file)
    time.sleep(0.2)
    for cmd in ['pause', 'play', 'stop', 'fullscreen', 'next', 'prev']:
        vlc.ctl(cmd)
    vlc.ctl('seek 10.5')
    vlc.ctl('volume 256')
    time.sleep(0.2)
    cmds = log_file.read_text().strip().split('\n')
    assert 'pause' in cmds
    assert 'play' in cmds
    assert 'seek 10.5' in cmds
    assert 'volume 256' in cmds
    vlc.stop()


def test_ctl_invalid_commands(fake_binary, temp_dir):
    binary, log_file, ready_file = fake_binary
    vlc = Vlc(binary=binary, state_dir=temp_dir)
    ready_file.unlink(missing_ok=True)
    vlc.play('http://example.com/video.mp4', extra_args=['--fake-log', str(log_file), '--fake-ready', str(ready_file)])
    assert wait_ready(ready_file)
    time.sleep(0.2)
    with pytest.raises(ValueError):
        vlc.ctl('invalid')
    with pytest.raises(ValueError):
        vlc.ctl('seek')
    with pytest.raises(ValueError):
        vlc.ctl('seek abc')
    with pytest.raises(ValueError):
        vlc.ctl('volume')
    with pytest.raises(ValueError):
        vlc.ctl('volume 600')
    with pytest.raises(ValueError):
        vlc.ctl('volume -1')
    vlc.stop()


def test_status(fake_binary, temp_dir):
    binary, log_file, ready_file = fake_binary
    vlc = Vlc(binary=binary, state_dir=temp_dir)
    st = vlc.status()
    assert st['playing'] is False
    assert st['pid'] is None
    ready_file.unlink(missing_ok=True)
    vlc.play('http://example.com/video.mp4', extra_args=['--fake-log', str(log_file), '--fake-ready', str(ready_file)])
    assert wait_ready(ready_file)
    time.sleep(0.2)
    st = vlc.status()
    assert st['playing'] is True
    assert st['pid'] is not None
    assert st['url'] == 'http://example.com/video.mp4'
    assert st['port'] is not None
    vlc.stop()
    time.sleep(0.1)
    st = vlc.status()
    assert st['playing'] is False


def test_stop(fake_binary, temp_dir):
    binary, log_file, ready_file = fake_binary
    vlc = Vlc(binary=binary, state_dir=temp_dir)
    ready_file.unlink(missing_ok=True)
    vlc.play('http://example.com/video.mp4', extra_args=['--fake-log', str(log_file), '--fake-ready', str(ready_file)])
    assert wait_ready(ready_file)
    time.sleep(0.2)
    vlc.stop()
    time.sleep(0.2)
    cmds = log_file.read_text().strip().split('\n')
    assert 'quit' in cmds or 'stop' in cmds
    st = vlc.status()
    assert st['playing'] is False


def test_socks_option(fake_binary, temp_dir):
    binary, log_file, ready_file = fake_binary
    vlc = Vlc(binary=binary, socks='127.0.0.1:9050', state_dir=temp_dir)
    ready_file.unlink(missing_ok=True)
    vlc.play('http://example.com/video.mp4', extra_args=['--fake-log', str(log_file), '--fake-ready', str(ready_file)])
    assert wait_ready(ready_file)
    time.sleep(0.2)
    vlc.stop()


def test_fullscreen_option(fake_binary, temp_dir):
    binary, log_file, ready_file = fake_binary
    vlc = Vlc(binary=binary, state_dir=temp_dir)
    ready_file.unlink(missing_ok=True)
    vlc.play('http://example.com/video.mp4', fullscreen=True, extra_args=['--fake-log', str(log_file), '--fake-ready', str(ready_file)])
    assert wait_ready(ready_file)
    time.sleep(0.2)
    vlc.stop()


def test_state_persistence(fake_binary, temp_dir):
    binary, log_file, ready_file = fake_binary
    vlc = Vlc(binary=binary, state_dir=temp_dir)
    ready_file.unlink(missing_ok=True)
    vlc.play('http://example.com/video.mp4', extra_args=['--fake-log', str(log_file), '--fake-ready', str(ready_file)])
    assert wait_ready(ready_file)
    time.sleep(0.2)
    state_file = temp_dir / 'state.json'
    assert state_file.exists()
    data = json.loads(state_file.read_text())
    assert data['url'] == 'http://example.com/video.mp4'
    assert data['pid'] is not None
    assert data['port'] is not None
    vlc.stop()
    assert not state_file.exists()


if __name__ == '__main__':
    pytest.main([__file__, '-q'])