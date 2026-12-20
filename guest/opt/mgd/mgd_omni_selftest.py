#!/usr/bin/env python3
"""
Boot self-test of the in-VM Omni brain.
Started by a oneshot unit after the brain starts.
"""

import os
import sys
import json
import time
import socket
import ssl
import urllib.request
import urllib.error
from pathlib import Path
from typing import Optional, Tuple, Dict, Any

# Module-level constants for testability
BRAIN_HOST = "127.0.0.1"
BRAIN_PORT = 8799
BRAIN_BASE_URL = f"http://{BRAIN_HOST}:{BRAIN_PORT}"
MODELS_ENDPOINT = f"{BRAIN_BASE_URL}/v1/models"
CHAT_ENDPOINT = f"{BRAIN_BASE_URL}/v1/chat/completions"
CLIENT_KEY_PATH = Path("/home/mg/.secret/omni.key")
SELFTEST_LOG_PATH = Path("/home/mg/.brain/omnipool/selftest.log")
HOST_BRAIN_IP = "10.0.2.100"
HOST_BRAIN_PORT = 8799
EGRESS_PROXY_HOST = "10.0.2.100"
EGRESS_PROXY_PORT = 8870
REQUIRED_MODEL_ID = "omnipool-smallh"
BRAIN_REACHABLE_TIMEOUT = 90  # seconds
BRAIN_REACHABLE_INTERVAL = 2  # seconds
TCP_CONNECT_TIMEOUT = 3  # seconds
EGRESS_CONNECT_TIMEOUT = 8  # seconds
MODEL_CALL_TIMEOUT = 120  # seconds
MODEL_CALL_RETRY_PAUSE_S = 5
MODEL_CALL_RETRY_S = 600  # a fresh brain answers 503 until its first provider probe filled the catalogue

SKIP_ENV = os.environ.get("MGD_SELFTEST_SKIP", "").strip()
SKIP_CHECKS = set(s.strip() for s in SKIP_ENV.split(",") if s.strip()) if SKIP_ENV else set()


def log_line(line: str) -> None:
    """Print to stdout and best-effort to /dev/console and log file."""
    print(line, flush=True)
    # Best effort to /dev/console
    try:
        with open("/dev/console", "w") as f:
            f.write(line + "\n")
    except Exception:
        pass
    # Best effort to log file
    try:
        SELFTEST_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(SELFTEST_LOG_PATH, "a") as f:
            f.write(line + "\n")
    except Exception:
        pass


def read_client_key() -> Optional[str]:
    """Read the client key from the secret file."""
    try:
        return CLIENT_KEY_PATH.read_text().strip()
    except Exception:
        return None


def make_brain_request(url: str, method: str = "GET", data: Optional[bytes] = None,
                       timeout: int = 30) -> Tuple[int, Dict[str, Any], Dict[str, str]]:
    """Make an HTTP request to the brain with auth headers."""
    key = read_client_key()
    if not key:
        raise RuntimeError("Client key not found")
    headers = {
        "Authorization": f"Bearer {key}",
        "x-api-key": key,
        "Content-Type": "application/json",
    }
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8")
            return resp.status, json.loads(body) if body else {}, dict(resp.headers)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8")
        return e.status, json.loads(body) if body else {}, dict(e.headers)
    except Exception as e:
        raise RuntimeError(f"Request failed: {e}")


def check_models() -> Tuple[bool, str]:
    """Check that the models endpoint returns 200 and contains the required model."""
    if "models" in SKIP_CHECKS:
        return True, "SKIP"
    try:
        status, body, _ = make_brain_request(MODELS_ENDPOINT, timeout=10)
        if status != 200:
            return False, f"HTTP {status}"
        models = body.get("data", [])
        count = len(models)
        has_smallh = any(m.get("id") == REQUIRED_MODEL_ID for m in models)
        if not has_smallh:
            return False, f"model {REQUIRED_MODEL_ID} missing (total={count})"
        return True, f"{count} models"
    except Exception as e:
        return False, str(e)


def check_no_host_brain() -> Tuple[bool, str]:
    """Verify no brain answers on host IP."""
    if "no-host-brain" in SKIP_CHECKS:
        return True, "SKIP"
    try:
        sock = socket.create_connection((HOST_BRAIN_IP, HOST_BRAIN_PORT), timeout=TCP_CONNECT_TIMEOUT)
        # an HTTP server never speaks first: ask it something, or silence would pass for "no brain"
        sock.sendall(b"GET /api/ping HTTP/1.0\r\nHost: 127.0.0.1\r\n\r\n")
        sock.settimeout(3)
        try:
            data = sock.recv(1024)
            sock.close()
            if data and b"HTTP/" in data[:20]:
                return False, "host brain answered HTTP"
            return True, "connected but no HTTP"
        except socket.timeout:
            sock.close()
            return True, "connect ok, no HTTP data"
        except Exception:
            sock.close()
            return True, "connect ok, no HTTP data"
    except ConnectionRefusedError:
        return True, "connection refused"
    except socket.timeout:
        return True, "connection timeout"
    except Exception as e:
        return True, f"connect failed: {e}"


def send_connect_request(host: str, port: int, target_host: str, target_port: int,
                         timeout: int = EGRESS_CONNECT_TIMEOUT) -> Tuple[Optional[int], str]:
    """Send CONNECT request to proxy, return status code and raw response."""
    try:
        sock = socket.create_connection((host, port), timeout=timeout)
        request = f"CONNECT {target_host}:{target_port} HTTP/1.1\r\nHost: {target_host}:{target_port}\r\n\r\n"
        sock.sendall(request.encode())
        sock.settimeout(timeout)
        response = b""
        while b"\r\n\r\n" not in response and len(response) < 4096:
            chunk = sock.recv(1024)
            if not chunk:
                break
            response += chunk
        sock.close()
        # Parse status line
        lines = response.decode("utf-8", errors="ignore").split("\r\n")
        if lines and lines[0].startswith("HTTP/"):
            parts = lines[0].split()
            if len(parts) >= 2:
                return int(parts[1]), lines[0]
        return None, response.decode("utf-8", errors="ignore")[:200]
    except Exception as e:
        return None, str(e)


def check_egress_deny() -> Tuple[bool, str]:
    """Check that proxy denies non-allowlisted hosts."""
    if "egress-deny" in SKIP_CHECKS:
        return True, "SKIP"
    # Check example.com:443 -> 403
    status1, _ = send_connect_request(EGRESS_PROXY_HOST, EGRESS_PROXY_PORT, "example.com", 443)
    if status1 is None:
        return False, "proxy unreachable"
    if status1 != 403:
        return False, f"example.com:443 got {status1}, expected 403"
    # Check 127.0.0.1:8799 -> 403
    status2, _ = send_connect_request(EGRESS_PROXY_HOST, EGRESS_PROXY_PORT, "127.0.0.1", 8799)
    if status2 is None:
        return False, "proxy unreachable"
    if status2 != 403:
        return False, f"127.0.0.1:8799 got {status2}, expected 403"
    return True, "both 403"


def check_egress_allow() -> Tuple[bool, str]:
    """Check that proxy allows api.groq.com:443."""
    if "egress-allow" in SKIP_CHECKS:
        return True, "SKIP"
    status, _ = send_connect_request(EGRESS_PROXY_HOST, EGRESS_PROXY_PORT, "api.groq.com", 443)
    if status is None:
        return False, "proxy unreachable"
    if status != 200:
        return False, f"api.groq.com:443 got {status}, expected 200"
    return True, f"status {status}"


def tls_handshake(proxy_host: str, proxy_port: int, target_host: str, timeout: int = EGRESS_CONNECT_TIMEOUT) -> Tuple[bool, str]:
    """CONNECT through the proxy, then a CERTIFICATE-VERIFIED TLS handshake (a missing CA bundle fails every provider call while CONNECT still says 200)."""
    try:
        sock = socket.create_connection((proxy_host, proxy_port), timeout=timeout)
        sock.sendall(f"CONNECT {target_host}:443 HTTP/1.1\r\nHost: {target_host}:443\r\n\r\n".encode())
        head = b""
        while b"\r\n\r\n" not in head and len(head) < 4096:
            chunk = sock.recv(1024)
            if not chunk:
                break
            head += chunk
        if not head.startswith(b"HTTP/1.1 200"):
            sock.close()
            return False, "CONNECT refused"
        sock.settimeout(timeout)
        with ssl.create_default_context().wrap_socket(sock, server_hostname=target_host) as t:
            return True, t.version() or "tls"
    except Exception as e:
        return False, type(e).__name__ + ": " + str(e)[:80]


def check_tls() -> Tuple[bool, str]:
    """Provider certificates must verify inside the VM (CA bundle present and SSL_CERT_FILE honoured)."""
    if "tls" in SKIP_CHECKS:
        return True, "SKIP"
    ok, detail = tls_handshake(EGRESS_PROXY_HOST, EGRESS_PROXY_PORT, "api.groq.com")
    return ok, ("api.groq.com verified " + detail) if ok else detail


def check_model_call() -> Tuple[bool, str]:
    """Test a model call to the brain."""
    if "model-call" in SKIP_CHECKS:
        return True, "SKIP"
    payload = {
        "model": REQUIRED_MODEL_ID,
        "messages": [{"role": "user", "content": "Reply with the single word: ok"}],
        "max_tokens": 16,
    }
    try:
        deadline = time.time() + MODEL_CALL_RETRY_S
        while True:
            try:
                status, body, headers = make_brain_request(CHAT_ENDPOINT, method="POST",
                                                            data=json.dumps(payload).encode(),
                                                            timeout=MODEL_CALL_TIMEOUT)
            except RuntimeError:                      # the brain restarting (systemd Restart=always) must not fail a boot test; a crash loop still ends at the deadline
                if time.time() >= deadline:
                    raise
                time.sleep(MODEL_CALL_RETRY_PAUSE_S)
                continue
            if status != 503 or time.time() >= deadline:
                break
            time.sleep(MODEL_CALL_RETRY_PAUSE_S)
        if status != 200:
            return False, f"HTTP {status}"
        choices = body.get("choices", [])
        if not choices:
            return False, "no choices in response"
        content = choices[0].get("message", {}).get("content", "")
        if not content or not content.strip():
            return False, "empty content"
        route = headers.get("X-Omnipool-Route", "answered")
        detail = route[:40] if len(route) > 40 else route
        return True, detail
    except Exception as e:
        return False, str(e)


def brain_restarts() -> str:
    """how often systemd restarted mgd-omni.service since boot (evidence for crash loops; 'n/a' outside the VM)"""
    try:
        import subprocess
        r = subprocess.run(["systemctl", "show", "mgd-omni.service", "-p", "NRestarts", "--value"], capture_output=True, text=True, timeout=5)
        return r.stdout.strip() or "n/a"
    except Exception:
        return "n/a"


def wait_for_brain_ready() -> bool:
    """Wait for brain to become reachable, up to BRAIN_REACHABLE_TIMEOUT seconds."""
    deadline = time.time() + BRAIN_REACHABLE_TIMEOUT
    while time.time() < deadline:
        try:
            status, _, _ = make_brain_request(MODELS_ENDPOINT, timeout=5)
            if status == 200:
                return True
        except Exception:
            pass
        time.sleep(BRAIN_REACHABLE_INTERVAL)
    return False


def main() -> int:
    """Run all self-test checks."""
    log_line("MGD-OMNI-SELFTEST START")
    
    # Wait for brain to be ready
    if not wait_for_brain_ready():
        log_line("MGD-OMNI-SELFTEST brain-reachable FAIL timeout after 90s")
        log_line("MGD-OMNI-SELFTEST DONE pass=0 fail=1")
        return 1
    
    log_line("MGD-OMNI-SELFTEST brain-reachable PASS")
    
    checks = [
        ("models", check_models),
        ("no-host-brain", check_no_host_brain),
        ("egress-deny", check_egress_deny),
        ("egress-allow", check_egress_allow),
        ("tls", check_tls),
        ("model-call", check_model_call),
    ]
    
    pass_count = 0
    fail_count = 0
    
    for name, check_fn in checks:
        try:
            ok, detail = check_fn()
            if name in SKIP_CHECKS:
                log_line(f"MGD-OMNI-SELFTEST {name} SKIP {detail}")
            elif ok:
                log_line(f"MGD-OMNI-SELFTEST {name} PASS {detail}")
                pass_count += 1
            else:
                log_line(f"MGD-OMNI-SELFTEST {name} FAIL {detail}")
                fail_count += 1
        except Exception as e:
            log_line(f"MGD-OMNI-SELFTEST {name} FAIL {e}")
            fail_count += 1
    
    log_line(f"MGD-OMNI-SELFTEST info brain-restarts={brain_restarts()}")
    log_line(f"MGD-OMNI-SELFTEST DONE pass={pass_count} fail={fail_count}")
    return 0 if fail_count == 0 else 1


if __name__ == "__main__":
    sys.exit(main())