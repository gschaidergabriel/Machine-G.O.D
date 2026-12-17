import json
import os
import socket
import subprocess
import threading
import time
from pathlib import Path
from typing import Dict, Optional, Union


class Vlc:
    def __init__(self, binary: str = 'cvlc', socks: Optional[str] = None, state_dir: Optional[Union[str, Path]] = None):
        self.binary = binary
        self.socks = socks
        self.state_dir = Path(state_dir) if state_dir else Path.home() / '.mgd_vlc'
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._proc: Optional[subprocess.Popen] = None
        self._port: Optional[int] = None
        self._url: Optional[str] = None
        self._pid: Optional[int] = None

    def _pick_free_port(self) -> int:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(('127.0.0.1', 0))
            return s.getsockname()[1]

    def _validate_url(self, url: str) -> None:
        if not (url.startswith('http://') or url.startswith('https://') or
                url.startswith('rtmp://') or url.startswith('rtsp://') or
                url.startswith('udp://') or url.startswith('tcp://')):
            raise ValueError(f'Invalid URL scheme: {url}')

    def _write_state(self) -> None:
        state = {
            'pid': self._pid,
            'port': self._port,
            'url': self._url,
        }
        tmp = self.state_dir / 'state.json.tmp'
        with open(tmp, 'w') as f:
            json.dump(state, f)
        os.replace(tmp, self.state_dir / 'state.json')

    def _read_state(self) -> Dict:
        path = self.state_dir / 'state.json'
        if path.exists():
            with open(path) as f:
                return json.load(f)
        return {}

    def _stop_existing(self) -> None:
        state = self._read_state()
        port = state.get('port')
        if port:
            try:
                with socket.create_connection(('127.0.0.1', port), timeout=1) as sock:
                    sock.sendall(b'quit\n')
                time.sleep(0.3)
            except OSError:
                pass
        pid = state.get('pid')
        if pid:
            try:
                os.kill(pid, 15)
                time.sleep(0.2)
            except ProcessLookupError:
                pass

    def play(self, url: str, fullscreen: bool = False, extra_args: Optional[list] = None) -> Dict[str, Union[int, str]]:
        self._validate_url(url)
        with self._lock:
            self._stop_existing()
            self._port = self._pick_free_port()
            args = [
                self.binary,
                '--extraintf', 'rc',
                '--rc-host', f'127.0.0.1:{self._port}',
                '--play-and-exit',
            ]
            if fullscreen:
                args.append('--fullscreen')
            if self.socks:
                args.extend(['--socks', self.socks])
            if extra_args:
                args.extend(extra_args)
            args.append(url)
            self._proc = subprocess.Popen(args, start_new_session=True)
            self._pid = self._proc.pid
            self._url = url
            self._write_state()
            return {'pid': self._pid, 'port': self._port}

    def _send_cmd(self, cmd: str) -> str:
        if not self._port:
            raise RuntimeError('No active VLC instance')
        deadline = time.time() + 3
        last_err = None
        while time.time() < deadline:
            try:
                with socket.create_connection(('127.0.0.1', self._port), timeout=1) as sock:
                    sock.sendall((cmd + '\n').encode())
                    sock.settimeout(1)
                    data = sock.recv(4096)
                    return data.decode().strip()
            except (ConnectionRefusedError, socket.timeout, OSError) as e:
                last_err = e
                time.sleep(0.1)
        raise RuntimeError(f'RC connection failed: {last_err}')

    def ctl(self, cmd: str) -> str:
        valid = {'pause', 'play', 'stop', 'fullscreen', 'next', 'prev'}
        if cmd.startswith('seek '):
            try:
                val = float(cmd.split()[1])
            except (IndexError, ValueError):
                raise ValueError('seek requires a numeric argument')
        elif cmd.startswith('volume '):
            try:
                val = int(cmd.split()[1])
                if not 0 <= val <= 512:
                    raise ValueError
            except (IndexError, ValueError):
                raise ValueError('volume requires integer 0..512')
        elif cmd not in valid:
            raise ValueError(f'Invalid command: {cmd}')
        return self._send_cmd(cmd)

    def status(self) -> Dict[str, Union[bool, int, str, None]]:
        with self._lock:
            state = self._read_state()
            playing = False
            if self._proc and self._proc.poll() is None:
                playing = True
            return {
                'playing': playing,
                'pid': state.get('pid'),
                'url': state.get('url'),
                'port': state.get('port'),
            }

    def stop(self) -> None:
        with self._lock:
            if self._proc:
                try:  # graceful quit over rc first; fall back to terminate
                    with socket.create_connection(('127.0.0.1', self._port), timeout=0.5) as c:
                        c.sendall(b'quit\n')
                except (OSError, TypeError):
                    pass
                try:
                    self._proc.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    pass
                self._proc.terminate()
                try:
                    self._proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    self._proc.kill()
                    self._proc.wait()
                self._proc = None
            self._pid = None
            self._url = None
            self._port = None
            (self.state_dir / 'state.json').unlink(missing_ok=True)