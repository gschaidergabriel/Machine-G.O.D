#!/usr/bin/env python3
"""
Pytest for mgd_omni_selftest.py with local fake brain and proxy servers.
"""

import json
import threading
import time
import socket
import asyncio
import pytest
from http.server import HTTPServer, BaseHTTPRequestHandler
from unittest.mock import patch, MagicMock
from pathlib import Path
import sys

# Add the module to path
sys.path.insert(0, "/home/immortal369/mgd-brainvm-wt/guest/opt/mgd")
import mgd_omni_selftest as selftest
REAL_TLS_HANDSHAKE = selftest.tls_handshake


class FakeBrainHandler(BaseHTTPRequestHandler):
	"""HTTP handler for fake brain server."""
	
	models_response = {"data": [{"id": "omnipool-smallh"}, {"id": "other-model"}]}
	chat_response = {"choices": [{"message": {"content": "ok"}}]}
	route_header = "test-route"
	
	def do_GET(self):
		if self.path == "/v1/models":
			auth = self.headers.get("Authorization", "")
			api_key = self.headers.get("x-api-key", "")
			if auth.startswith("Bearer ") and api_key:
				self.send_response(200)
				self.send_header("Content-Type", "application/json")
				self.end_headers()
				self.wfile.write(json.dumps(self.models_response).encode())
			else:
				self.send_response(401)
				self.end_headers()
		else:
			self.send_response(404)
			self.end_headers()
	
	def do_POST(self):
		if self.path == "/v1/chat/completions":
			auth = self.headers.get("Authorization", "")
			api_key = self.headers.get("x-api-key", "")
			if auth.startswith("Bearer ") and api_key:
				self.send_response(200)
				self.send_header("Content-Type", "application/json")
				self.send_header("X-Omnipool-Route", self.route_header)
				self.end_headers()
				self.wfile.write(json.dumps(self.chat_response).encode())
			else:
				self.send_response(401)
				self.end_headers()
		else:
			self.send_response(404)
			self.end_headers()
	
	def log_message(self, format, *args):
		pass


class FakeProxyServer:
	"""Asyncio-based fake proxy server for CONNECT requests."""
	
	def __init__(self, host="127.0.0.1", port=0):
		self.host = host
		self.port = port
		self.server = None
		self.allowlist = {"api.groq.com:443"}
		self.deny_all = False
	
	async def handle_client(self, reader, writer):
		try:
			request = await reader.read(4096)
			request_str = request.decode("utf-8", errors="ignore")
			if not request_str.startswith("CONNECT "):
				writer.write(b"HTTP/1.1 400 Bad Request\r\n\r\n")
				await writer.drain()
				writer.close()
				return
			
			first_line = request_str.split("\r\n")[0]
			parts = first_line.split()
			if len(parts) < 2:
				writer.write(b"HTTP/1.1 400 Bad Request\r\n\r\n")
				await writer.drain()
				writer.close()
				return
			
			target = parts[1]
			host_port = target.split(":")
			if len(host_port) != 2:
				writer.write(b"HTTP/1.1 400 Bad Request\r\n\r\n")
				await writer.drain()
				writer.close()
				return
			
			target_host, target_port = host_port[0], int(host_port[1])
			target_key = f"{target_host}:{target_port}"
			
			if self.deny_all or target_key not in self.allowlist:
				response = b"HTTP/1.1 403 Forbidden\r\n\r\n"
			else:
				response = b"HTTP/1.1 200 Connection Established\r\n\r\n"
			
			writer.write(response)
			await writer.drain()
		except Exception:
			pass
		finally:
			writer.close()
			await writer.wait_closed()
	
	async def start(self):
		self.server = await asyncio.start_server(self.handle_client, self.host, self.port)
		self.port = self.server.sockets[0].getsockname()[1]
	
	async def stop(self):
		if self.server:
			self.server.close()
			await self.server.wait_closed()


_brain_server = None
_brain_thread = None
_brain_port = None

def start_fake_brain(port, models_response=None, chat_response=None, route_header="test-route"):
	"""Start fake brain server in a thread."""
	global _brain_server, _brain_thread
	
	attrs = {}
	if models_response is not None:
		attrs['models_response'] = models_response
	if chat_response is not None:
		attrs['chat_response'] = chat_response
	if route_header is not None:
		attrs['route_header'] = route_header
	
	Handler = type('Handler', (FakeBrainHandler,), attrs)
	
	server = HTTPServer(("127.0.0.1", port), Handler)
	_brain_server = server
	_brain_thread = threading.Thread(target=server.serve_forever, daemon=True)
	_brain_thread.start()
	
	# Wait for server to be ready
	for _ in range(50):
		try:
			with socket.create_connection(("127.0.0.1", port), timeout=0.1):
				break
		except ConnectionRefusedError:
			time.sleep(0.02)
	
	return server


def stop_fake_brain():
	"""Stop the fake brain server."""
	global _brain_server
	if _brain_server:
		_brain_server.shutdown()
		_brain_server = None


_proxy_server = None
_proxy_thread = None
_proxy_port = None

def start_fake_proxy(start_port, deny_all=False):
	"""Start fake proxy server in a thread."""
	global _proxy_server, _proxy_thread, _proxy_port
	
	async def run():
		global _proxy_server, _proxy_port
		proxy = FakeProxyServer("127.0.0.1", start_port)
		proxy.deny_all = deny_all
		await proxy.start()
		_proxy_server = proxy
		_proxy_port = proxy.port
		try:
			await asyncio.Event().wait()
		finally:
			await proxy.stop()
	
	loop = asyncio.new_event_loop()
	asyncio.set_event_loop(loop)
	_proxy_thread = threading.Thread(target=lambda: loop.run_until_complete(run()), daemon=True)
	_proxy_thread.start()
	
	# Wait for server to be ready
	for _ in range(50):
		try:
			with socket.create_connection(("127.0.0.1", start_port), timeout=0.1):
				break
		except ConnectionRefusedError:
			time.sleep(0.02)
	
	return _proxy_port


def stop_fake_proxy():
	"""Stop the fake proxy server."""
	global _proxy_server
	if _proxy_server:
		# Can't easily stop asyncio server from another thread, just let it be daemon
		_proxy_server = None


@pytest.fixture(scope="function")
def fake_brain():
	"""Start a fake brain server on a free port."""
	sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
	sock.bind(("127.0.0.1", 0))
	port = sock.getsockname()[1]
	sock.close()
	
	start_fake_brain(port)
	yield port
	stop_fake_brain()


@pytest.fixture(scope="function")
def fake_proxy():
	"""Start a fake proxy server on a free port."""
	sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
	sock.bind(("127.0.0.1", 0))
	start_port = sock.getsockname()[1]
	sock.close()
	
	actual_port = start_fake_proxy(start_port, False)
	yield actual_port
	stop_fake_proxy()


@pytest.fixture(scope="function")
def fake_proxy_deny_all():
	"""Start a fake proxy server that denies all."""
	sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
	sock.bind(("127.0.0.1", 0))
	start_port = sock.getsockname()[1]
	sock.close()
	
	actual_port = start_fake_proxy(start_port, True)
	yield actual_port
	stop_fake_proxy()


@pytest.fixture(autouse=True)
def patch_constants(fake_brain, fake_proxy, fake_proxy_deny_all, tmp_path):
	"""Patch module constants for testing."""
	# Create a fake key file
	key_path = tmp_path / "omni.key"
	key_path.write_text("test-secret-key")
	
	# Create fake log directory
	log_dir = tmp_path / "brain" / "omnipool"
	log_dir.mkdir(parents=True)
	log_path = log_dir / "selftest.log"
	
	with patch.object(selftest, "BRAIN_PORT", fake_brain), \
		 patch.object(selftest, "BRAIN_BASE_URL", f"http://127.0.0.1:{fake_brain}"), \
		 patch.object(selftest, "MODELS_ENDPOINT", f"http://127.0.0.1:{fake_brain}/v1/models"), \
		 patch.object(selftest, "CHAT_ENDPOINT", f"http://127.0.0.1:{fake_brain}/v1/chat/completions"), \
		 patch.object(selftest, "CLIENT_KEY_PATH", key_path), \
		 patch.object(selftest, "SELFTEST_LOG_PATH", log_path), \
		 patch.object(selftest, "HOST_BRAIN_IP", "10.0.2.100"), \
		 patch.object(selftest, "HOST_BRAIN_PORT", 8799), \
		 patch.object(selftest, "EGRESS_PROXY_HOST", "127.0.0.1"), \
		 patch.object(selftest, "EGRESS_PROXY_PORT", fake_proxy), \
		 patch.object(selftest, "BRAIN_REACHABLE_TIMEOUT", 2), \
		 patch.object(selftest, "BRAIN_REACHABLE_INTERVAL", 0.1), \
		 patch.object(selftest, "TCP_CONNECT_TIMEOUT", 1), \
		 patch.object(selftest, "EGRESS_CONNECT_TIMEOUT", 2), \
		 patch.object(selftest, "MODEL_CALL_TIMEOUT", 5), \
		 patch.object(selftest, "tls_handshake", lambda *a, **k: (True, "TLSv1.3")), \
		 patch.object(selftest, "MODEL_CALL_RETRY_PAUSE_S", 0), \
		 patch.object(selftest, "MODEL_CALL_RETRY_S", 0):
		yield


def test_all_pass(patch_constants, capsys):
	"""Test all checks pass."""
	exit_code = selftest.main()
	
	assert exit_code == 0
	
	captured = capsys.readouterr()
	lines = captured.out.strip().split("\n")
	
	assert any("brain-reachable PASS" in line for line in lines)
	assert any("models PASS" in line and "2 models" in line for line in lines)
	assert any("no-host-brain PASS" in line for line in lines)
	assert any("egress-deny PASS" in line and "both 403" in line for line in lines)
	assert any("egress-allow PASS" in line and "status 200" in line for line in lines)
	assert any("tls PASS" in line and "verified" in line for line in lines)
	assert any("model-call PASS" in line and "test-route" in line for line in lines)
	assert any("DONE pass=6 fail=0" in line for line in lines)
	
	# Verify key never printed
	assert "test-secret-key" not in captured.out


def test_models_fail_missing_smallh(patch_constants, capsys, fake_brain):
	"""Test models check fails when smallh missing."""
	stop_fake_brain()
	start_fake_brain(fake_brain, models_response={"data": [{"id": "other-model"}]})
	time.sleep(0.1)
	
	exit_code = selftest.main()
	
	assert exit_code == 1
	
	captured = capsys.readouterr()
	assert "models FAIL" in captured.out
	assert "omnipool-smallh missing" in captured.out


def test_no_host_brain_fail(patch_constants, capsys):
	"""Test no-host-brain fails when listener answers HTTP."""
	# Start a fake HTTP server on a different port to simulate host brain
	host_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
	host_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
	host_sock.bind(("127.0.0.1", 0))
	host_port = host_sock.getsockname()[1]
	host_sock.close()
	
	# Use a simple HTTP server that responds
	def handler(*args, **kwargs):
		return FakeBrainHandler(*args, **kwargs)
	
	server = HTTPServer(("127.0.0.1", host_port), handler)
	thread = threading.Thread(target=server.serve_forever, daemon=True)
	thread.start()
	time.sleep(0.1)
	
	try:
		with patch.object(selftest, "HOST_BRAIN_IP", "127.0.0.1"), \
			 patch.object(selftest, "HOST_BRAIN_PORT", host_port):
			exit_code = selftest.main()
	finally:
		server.shutdown()
	
	assert exit_code == 1
	captured = capsys.readouterr()
	assert "no-host-brain FAIL" in captured.out
	assert "host brain answered HTTP" in captured.out


def test_egress_deny_fail(patch_constants, capsys):
	"""egress-deny must FAIL when the proxy lets a non-allowlisted host through (answers 200)."""
	with patch.object(selftest, "send_connect_request", lambda *a, **k: (200, "HTTP/1.1 200 ok")):
		exit_code = selftest.main()
	assert exit_code == 1
	out = capsys.readouterr().out
	assert "egress-deny FAIL" in out and "got 200" in out


def test_key_never_printed(patch_constants, capsys):
	"""Test that client key never appears in output."""
	exit_code = selftest.main()
	
	captured = capsys.readouterr()
	assert "test-secret-key" not in captured.out
	assert "Bearer test-secret-key" not in captured.out
	assert "x-api-key: test-secret-key" not in captured.out


def test_skip_env(patch_constants, monkeypatch, capsys):
	"""Checks named in MGD_SELFTEST_SKIP are skipped (the list is read at import: patch the parsed set)."""
	monkeypatch.setattr(selftest, "SKIP_CHECKS", {"model-call", "egress-allow"})
	exit_code = selftest.main()
	out = capsys.readouterr().out
	assert exit_code == 0
	assert "model-call SKIP" in out and "egress-allow SKIP" in out
	assert "models PASS" in out and "DONE pass=4 fail=0" in out


if __name__ == "__main__":
	pytest.main([__file__, "-v"])

def test_tls_fails_when_certificate_cannot_be_verified(patch_constants, capsys):
	"""the in-VM failure of 2026-12-15: CONNECT answers 200 but the TLS handshake cannot verify (no CA bundle) -> tls FAIL, never a silent pass."""
	with patch.object(selftest, "tls_handshake", lambda *a, **k: (False, "SSLCertVerificationError: unable to get local issuer certificate")):
		exit_code = selftest.main()
	assert exit_code == 1
	assert "tls FAIL" in capsys.readouterr().out


def test_tls_handshake_against_a_proxy_that_only_says_200_is_false():
	import threading
	srv = socket.socket()
	srv.bind(("127.0.0.1", 0))
	srv.listen(1)

	def serve():
		c, _ = srv.accept()
		c.recv(1024)
		c.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
		c.sendall(b"not a tls server")
		c.close()
	threading.Thread(target=serve, daemon=True).start()
	ok, detail = REAL_TLS_HANDSHAKE("127.0.0.1", srv.getsockname()[1], "api.groq.com", timeout=3)
	srv.close()
	assert ok is False and detail


def test_model_call_survives_a_brain_restart_window(patch_constants, monkeypatch):
	"""connection refused while systemd restarts the brain is retried until the deadline, then answers."""
	calls = {"n": 0}
	real = selftest.make_brain_request

	def flaky(url, *a, **k):
		if url == selftest.CHAT_ENDPOINT:
			calls["n"] += 1
			if calls["n"] < 3:
				raise RuntimeError("Request failed: <urlopen error [Errno 111] Connection refused>")
		return real(url, *a, **k)
	monkeypatch.setattr(selftest, "make_brain_request", flaky)
	monkeypatch.setattr(selftest, "MODEL_CALL_RETRY_S", 30)
	ok, detail = selftest.check_model_call()
	assert ok and calls["n"] == 3
