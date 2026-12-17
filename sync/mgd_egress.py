"""Allowlist-only HTTPS CONNECT proxy for isolated VMs."""

import asyncio
import ipaddress
import json
import logging
import os
import socket
import sys
import time
from pathlib import Path
from typing import Callable, Awaitable, FrozenSet, List, Optional, Tuple

__all__ = ["Egress", "load_allow", "public_only", "main"]


def load_allow(path: str) -> FrozenSet[str]:
    """Load allowlist from file. Returns frozenset of lowercased hostnames."""
    try:
        with open(path, "r") as f:
            hosts = set()
            for line in f:
                line = line.split("#", 1)[0].strip()
                if line:
                    hosts.add(line.lower())
            return frozenset(hosts)
    except FileNotFoundError:
        return frozenset()


def public_only(addrs: List[str]) -> List[str]:
    """Filter addresses to only globally routable ones."""
    result = []
    for addr in addrs:
        try:
            ip = ipaddress.ip_address(addr.split("%")[0])
            ip = getattr(ip, "ipv4_mapped", None) or ip           # ::ffff:127.0.0.1 is judged as 127.0.0.1
            if ip.is_global:
                result.append(addr)
        except ValueError:
            pass
    return result


class Egress:
    def __init__(
        self,
        allow_file: str,
        log_file: Optional[str] = None,
        ports: Tuple[int, ...] = (443,),
        resolver: Optional[Callable[[str, int], Awaitable[List[str]]]] = None,
        public_check: Optional[Callable[[List[str]], List[str]]] = None,
        idle: int = 600,
    ):
        self.allow_file = allow_file
        self.log_file = log_file
        self.ports = ports
        self.resolver = resolver or self._default_resolver
        self.public_check = public_check or public_only
        self.idle = idle
        self._allow: FrozenSet[str] = frozenset()
        self._allow_mtime: float = 0
        self._active_tunnels = 0
        self._tunnel_lock = asyncio.Lock()
        self._setup_logging()

    def _setup_logging(self):
        self.logger = logging.getLogger("mgd_egress")
        self.logger.setLevel(logging.INFO)
        self.logger.handlers.clear()
        handler = logging.FileHandler(self.log_file) if self.log_file else logging.StreamHandler(sys.stderr)
        handler.setFormatter(logging.Formatter("%(message)s"))
        self.logger.addHandler(handler)
        self.logger.propagate = False

    def _reload_allow(self):
        try:
            mtime = os.path.getmtime(self.allow_file)
            if mtime != self._allow_mtime:
                self._allow = load_allow(self.allow_file)
                self._allow_mtime = mtime
        except FileNotFoundError:
            self._allow = frozenset()
            self._allow_mtime = 0

    async def _default_resolver(self, host: str, port: int) -> List[str]:
        try:
            infos = await asyncio.get_running_loop().getaddrinfo(host, port, family=socket.AF_UNSPEC, type=socket.SOCK_STREAM)
            return [info[4][0] for info in infos]
        except (OSError, socket.gaierror):
            return []

    async def _read_request_head(self, reader: asyncio.StreamReader) -> Optional[bytes]:
        try:
            return await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=10.0)   # the WHOLE head, or trailing header bytes would leak into the tunnel
        except asyncio.TimeoutError:
            return None
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, ConnectionError):
            return b"\r\n\r\n"                                                            # garbage or early close: answered as malformed

    def _parse_connect(self, head: bytes) -> Tuple[Optional[str], Optional[int], Optional[str]]:
        try:
            lines = head.decode("iso-8859-1").split("\r\n")
            if not lines:
                return None, None, "malformed"
            request_line = lines[0].strip()
            parts = request_line.split()
            if len(parts) != 3:
                return None, None, "malformed"
            method, target, version = parts
            if method != "CONNECT":
                return None, None, "method-not-allowed"
            if ":" not in target:
                return None, None, "malformed"
            host, port_str = target.rsplit(":", 1)
            host = host.strip("[]").lower()
            try:
                port = int(port_str)
            except ValueError:
                return None, None, "malformed"
            return host, port, None
        except Exception:
            return None, None, "malformed"

    async def _log_connection(
        self,
        host: str,
        port: int,
        verdict: str,
        reason: str,
        up: int,
        down: int,
        start_time: float,
    ):
        entry = {
            "ts": time.time(),
            "host": str(host)[:255],
            "port": port,
            "verdict": verdict,
            "reason": reason,
            "up": up,
            "down": down,
            "ms": int((time.time() - start_time) * 1000),
        }
        self.logger.info(json.dumps(entry, sort_keys=True))

    async def _pump(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        counters: List[int],
        direction: int,
    ):
        try:
            while True:
                data = await asyncio.wait_for(reader.read(65536), timeout=self.idle)
                if not data:
                    break
                writer.write(data)
                await writer.drain()
                counters[direction] += len(data)
        except (asyncio.TimeoutError, ConnectionError, asyncio.CancelledError):
            pass
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass

    async def handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        start_time = time.time()
        up = down = 0
        host = port = ""
        verdict = "deny"
        reason = "unknown"

        self._reload_allow()

        head = await self._read_request_head(reader)
        if head is None:
            reason = "timeout"
            writer.write(b"HTTP/1.1 408 Request Timeout\r\n\r\n")
            await writer.drain()
            await self._log_connection("", 0, verdict, reason, up, down, start_time)
            writer.close()
            return

        if len(head) > 8192:
            reason = "head-too-large"
            writer.write(b"HTTP/1.1 431 Request Header Fields Too Large\r\n\r\n")
            await writer.drain()
            await self._log_connection("", 0, verdict, reason, up, down, start_time)
            writer.close()
            return

        host, port, parse_error = self._parse_connect(head)
        if parse_error:
            if parse_error == "method-not-allowed":
                reason = "method-not-allowed"
                writer.write(b"HTTP/1.1 405 Method Not Allowed\r\n\r\n")
            else:
                reason = "malformed"
                writer.write(b"HTTP/1.1 400 Bad Request\r\n\r\n")
            await writer.drain()
            await self._log_connection(host or "", port or 0, verdict, reason, up, down, start_time)
            writer.close()
            return

        if host not in self._allow:
            reason = "host-not-allowed"
            writer.write(b"HTTP/1.1 403 Forbidden\r\n\r\n")
            await writer.drain()
            await self._log_connection(host, port, verdict, reason, up, down, start_time)
            writer.close()
            return

        if port not in self.ports:
            reason = "port-not-allowed"
            writer.write(b"HTTP/1.1 403 Forbidden\r\n\r\n")
            await writer.drain()
            await self._log_connection(host, port, verdict, reason, up, down, start_time)
            writer.close()
            return

        try:
            addrs = await asyncio.wait_for(self.resolver(host, port), timeout=15.0)
        except Exception:
            addrs = []
        if not addrs:
            reason = "dns-failed"
            writer.write(b"HTTP/1.1 502 Bad Gateway\r\n\r\n")
            await writer.drain()
            await self._log_connection(host, port, verdict, reason, up, down, start_time)
            writer.close()
            return

        public_addrs = self.public_check(addrs)
        if not public_addrs:
            reason = "non-public-address"
            writer.write(b"HTTP/1.1 403 Forbidden\r\n\r\n")
            await writer.drain()
            await self._log_connection(host, port, verdict, reason, up, down, start_time)
            writer.close()
            return

        async with self._tunnel_lock:
            if self._active_tunnels >= 64:
                reason = "too-many-tunnels"
                writer.write(b"HTTP/1.1 503 Service Unavailable\r\n\r\n")
                await writer.drain()
                await self._log_connection(host, port, verdict, reason, up, down, start_time)
                writer.close()
                return
            self._active_tunnels += 1

        upstream_reader = upstream_writer = None
        counters = [0, 0]
        try:
            for addr in public_addrs:
                try:
                    upstream_reader, upstream_writer = await asyncio.wait_for(
                        asyncio.open_connection(addr, port), timeout=15.0
                    )
                    break
                except (OSError, asyncio.TimeoutError):
                    continue

            if not upstream_writer:
                reason = "connect-failed"
                writer.write(b"HTTP/1.1 502 Bad Gateway\r\n\r\n")
                await writer.drain()
                await self._log_connection(host, port, verdict, reason, up, down, start_time)
                return

            writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
            await writer.drain()

            verdict = "allow"
            reason = "ok"

            await asyncio.gather(
                self._pump(reader, upstream_writer, counters, 0),
                self._pump(upstream_reader, writer, counters, 1),
            )
            up, down = counters

        except Exception:
            reason = "tunnel-error"
            up, down = counters
        finally:
            for w in (upstream_writer, writer):
                try:
                    if w:
                        w.close()
                        await w.wait_closed()
                except Exception:
                    pass
            async with self._tunnel_lock:
                self._active_tunnels = max(0, self._active_tunnels - 1)
            await self._log_connection(host, port, verdict, reason, up, down, start_time)

    async def serve(self, port: int = 8870):
        server = await asyncio.start_server(self.handle_client, "127.0.0.1", port)
        async with server:
            await server.serve_forever()


def main(argv: List[str]):
    import os
    if len(argv) < 2 or argv[1] != "serve":
        print("Usage: python3 mgd_egress.py serve [PORT]", file=sys.stderr)
        sys.exit(1)

    port = int(argv[2]) if len(argv) > 2 else int(os.environ.get("MGD_EGRESS_PORT", "8870"))
    allow_file = os.environ.get("MGD_EGRESS_ALLOW", str(Path(__file__).parent.parent / "host" / "egress-allow.txt"))
    log_file = os.environ.get("MGD_EGRESS_LOG")

    egress = Egress(allow_file=allow_file, log_file=log_file)
    asyncio.run(egress.serve(port))


if __name__ == "__main__":
    main(sys.argv)