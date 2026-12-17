"""Contract tests for sync/mgd_egress.py: allowlist-only CONNECT proxy. No internet: the upstream is a local echo server."""
import asyncio
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_egress as E  # noqa: E402


class Env:
    """echo server (fake upstream) + proxy on ephemeral ports, with a log file and an allow file in tmp"""

    def __init__(self, tmp, allow="good.test\n", **kw):
        self.tmp, self.seen, self.got = tmp, 0, bytearray()
        self.allow = os.path.join(tmp, "allow.txt")
        if allow is not None:
            open(self.allow, "w").write(allow)
        self.log = os.path.join(tmp, "egress.log")
        self.kw = kw

    async def __aenter__(self):
        async def echo(r, w):
            self.seen += 1
            try:
                while d := await r.read(4096):
                    self.got += d
                    w.write(d)
                    await w.drain()
            except OSError:
                pass
            w.close()
        self.up = await asyncio.start_server(echo, "127.0.0.1", 0)
        self.up_port = self.up.sockets[0].getsockname()[1]

        async def res(host, port):
            return ["127.0.0.1"]
        kw = dict(ports=(self.up_port,), resolver=res, public_check=lambda a: a)
        kw.update(self.kw)
        self.eg = E.Egress(self.allow, self.log, **kw)
        self.px = await asyncio.start_server(self.eg.handle_client, "127.0.0.1", 0)
        self.px_port = self.px.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *a):
        for s in (self.px, self.up):
            s.close()
            await s.wait_closed()

    async def req(self, head, payload=None, split=None):
        r, w = await asyncio.open_connection("127.0.0.1", self.px_port)
        if split:
            w.write(head[:split])
            await w.drain()
            await asyncio.sleep(0.1)
            w.write(head[split:])
        else:
            w.write(head)
        await w.drain()
        status = (await asyncio.wait_for(r.readline(), 5)).decode().strip()
        echoed = b""
        if status.startswith("HTTP/1.1 200"):
            await r.readuntil(b"\r\n")
            if payload:
                w.write(payload)
                await w.drain()
                echoed = await asyncio.wait_for(r.readexactly(len(payload)), 5)
        w.close()
        await asyncio.sleep(0.15)
        return status, echoed

    def connect(self, host="good.test", port=None):
        return ("CONNECT %s:%d HTTP/1.1\r\nHost: %s\r\nAuthorization: Basic SECRETSECRET\r\n\r\n" % (host, port or self.up_port, host)).encode()

    def lines(self):
        return [json.loads(x) for x in open(self.log) if x.strip()]


def run(coro):
    return asyncio.run(coro)


def test_allowed_host_tunnels_bytes_both_ways_and_logs_counts(tmp_path):
    async def t():
        async with Env(str(tmp_path)) as e:
            st, echoed = await e.req(e.connect(), b"hello-tunnel")
            assert st.startswith("HTTP/1.1 200") and echoed == b"hello-tunnel"
            l = e.lines()[-1]
            assert l["verdict"] == "allow" and l["host"] == "good.test" and l["up"] > 0 and l["down"] > 0
    run(t())


def test_host_not_in_file_is_403_and_never_reaches_upstream(tmp_path):
    async def t():
        async with Env(str(tmp_path)) as e:
            st, _ = await e.req(e.connect("evil.test"))
            assert " 403 " in st and e.seen == 0 and e.lines()[-1]["reason"] == "host-not-allowed"
    run(t())


def test_other_port_is_403(tmp_path):
    async def t():
        async with Env(str(tmp_path)) as e:
            st, _ = await e.req(e.connect(port=80))
            assert " 403 " in st and e.seen == 0 and e.lines()[-1]["reason"] == "port-not-allowed"
    run(t())


def test_plain_http_method_is_405_and_garbage_is_400(tmp_path):
    async def t():
        async with Env(str(tmp_path)) as e:
            assert " 405 " in (await e.req(b"GET http://good.test/ HTTP/1.1\r\nHost: good.test\r\n\r\n"))[0]
            assert " 400 " in (await e.req(b"\x00\x01garbage\r\n\r\n"))[0]
            assert e.seen == 0
    run(t())


def test_allow_file_edit_takes_effect_without_restart(tmp_path):
    async def t():
        async with Env(str(tmp_path), allow="other.test\n") as e:
            assert " 403 " in (await e.req(e.connect()))[0]
            open(e.allow, "w").write("# comment\ngood.test  # trailing\n")
            os.utime(e.allow, (1, 2))
            assert (await e.req(e.connect(), b"x"))[0].startswith("HTTP/1.1 200")
    run(t())


def test_missing_allow_file_denies_everything(tmp_path):
    async def t():
        async with Env(str(tmp_path), allow=None) as e:
            assert " 403 " in (await e.req(e.connect()))[0] and e.seen == 0
    run(t())


@pytest.mark.parametrize("addr", ["127.0.0.1", "10.0.0.5", "169.254.1.1", "::1", "::ffff:127.0.0.1", "192.168.1.1", "0.0.0.0"])
def test_non_public_addresses_are_refused_even_for_an_allowed_name(tmp_path, addr):
    async def res(host, port):
        return [addr]

    async def t():
        async with Env(str(tmp_path), resolver=res, public_check=E.public_only) as e:
            st, _ = await e.req(e.connect())
            assert " 403 " in st and e.seen == 0 and e.lines()[-1]["reason"] == "non-public-address"
    run(t())


def test_public_only_keeps_global_and_drops_the_rest():
    assert E.public_only(["8.8.8.8"]) == ["8.8.8.8"]
    assert E.public_only(["8.8.8.8", "10.0.0.1"]) == ["8.8.8.8"] and E.public_only([]) == []


def test_split_head_does_not_leak_header_bytes_into_the_tunnel(tmp_path):
    async def t():
        async with Env(str(tmp_path)) as e:
            st, echoed = await e.req(e.connect(), b"PAYLOAD", split=20)
            assert st.startswith("HTTP/1.1 200") and echoed == b"PAYLOAD" and bytes(e.got) == b"PAYLOAD"
    run(t())


def test_65th_tunnel_gets_503_and_the_counter_returns_to_zero(tmp_path):
    async def t():
        async with Env(str(tmp_path)) as e:
            conns = []
            for _ in range(64):
                r, w = await asyncio.open_connection("127.0.0.1", e.px_port)
                w.write(e.connect())
                await w.drain()
                assert (await r.readline()).startswith(b"HTTP/1.1 200")
                await r.readuntil(b"\r\n")
                conns.append(w)
            st, _ = await e.req(e.connect())
            assert " 503 " in st
            for w in conns:
                w.close()
            await asyncio.sleep(0.5)
            assert e.eg._active_tunnels == 0
    run(t())


def test_log_has_hosts_only(tmp_path):
    async def t():
        async with Env(str(tmp_path)) as e:
            await e.req(e.connect(), b"PAYLOAD-BYTES")
            await e.req(b"GET /secret/path HTTP/1.1\r\n\r\n")
            raw = open(e.log).read()
            for bad in ("Authorization", "SECRETSECRET", "/secret/path", "PAYLOAD-BYTES", "127.0.0.1"):
                assert bad not in raw, bad
    run(t())


def test_default_resolver_really_resolves_a_name():
    """regression: asyncio.getaddrinfo does not exist (the loop's does); every injected-resolver test missed it"""
    async def t():
        eg = E.Egress("/nonexistent", "/dev/null")
        addrs = await eg._default_resolver("localhost", 443)
        assert "127.0.0.1" in addrs or "::1" in addrs
    run(t())
