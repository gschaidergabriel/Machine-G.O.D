"""Acceptance tests (controller-written) for the Bright Data MCP integration on the HOST side of Machine God's browser bridge.
The API token never leaves the host (vault file / env), the guest only sees results. Public data only; never used to get around a block a site put up.
Run: python3 -m pytest -q -p no:cacheprovider guest/opt/mgd/test_mgd_brightdata.py"""
import json, os, sys, tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_brightdata as bd
import mgd_browser


class Server:
    """Fake hosted MCP endpoint speaking JSON-RPC over HTTP (streamable-HTTP style, one JSON or SSE reply per POST)."""
    def __init__(self, sse=False):
        self.reqs, self.sse = [], sse

    def post(self, url, headers, body):
        m = json.loads(body)
        self.reqs.append((url, dict(headers), m))
        if m["method"] == "initialize":
            return 200, {"mcp-session-id": "s1"}, json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": {"protocolVersion": "2025-03-26", "capabilities": {}}})
        if m["method"].startswith("notifications/"):
            return 202, {}, ""
        txt = json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": {"content": [{"type": "text", "text": "RESULT for " + json.dumps(m["params"]["arguments"])}]}})
        return 200, {}, ("event: message\ndata: " + txt + "\n\n") if self.sse else txt


def test_call_tool_does_the_mcp_handshake_and_returns_text():
    s = Server()
    out = bd.call_tool("search_engine", {"query": "reolink e1 outdoor"}, "TOK123", s.post)
    assert "RESULT for" in out and "reolink e1 outdoor" in out
    assert [r[2]["method"] for r in s.reqs] == ["initialize", "notifications/initialized", "tools/call"]
    assert s.reqs[2][1].get("Mcp-Session-Id") == "s1" and "TOK123" in s.reqs[0][0]


def test_sse_reply_is_parsed():
    assert "RESULT for" in bd.call_tool("web_fetch", {"url": "https://example.org"}, "T", Server(sse=True).post)


def test_only_the_four_public_data_tools_are_mapped_and_browser_tools_are_not():
    assert bd.TOOLS == {"bd_search": "search_engine", "bd_fetch": "web_fetch", "bd_scrapers": "search_scrapers", "bd_scrape": "run_scraper"}


def test_no_token_means_a_clear_503_and_no_network_call():
    s = Server()
    code, out = bd.handle("bd_search", {"query": "x"}, token="", post=s.post)
    assert code == 503 and "token" in out["error"].lower() and s.reqs == []


def test_token_is_loaded_from_env_or_file_and_never_in_results():
    d = tempfile.mkdtemp(); f = os.path.join(d, "bd.key"); open(f, "w").write("FILETOKEN\n")
    assert bd.load_token({"BRIGHTDATA_API_TOKEN": "ENVTOKEN"}, [f]) == "ENVTOKEN"
    assert bd.load_token({}, [f]) == "FILETOKEN" and bd.load_token({}, [os.path.join(d, "none")]) == ""
    code, out = bd.handle("bd_search", {"query": "q"}, token="SECRETTOK", post=Server().post)
    assert code == 200 and "SECRETTOK" not in json.dumps(out)


def test_fetch_refuses_private_sites_and_hosts_in_cooldown():
    s = Server()
    assert bd.handle("bd_fetch", {"url": "https://web.whatsapp.com/"}, token="T", post=s.post)[0] == 403
    assert bd.handle("bd_fetch", {"url": "https://accounts.google.com/x"}, token="T", post=s.post)[0] == 403
    assert bd.handle("bd_fetch", {"url": "file:///etc/passwd"}, token="T", post=s.post)[0] == 400
    code, out = bd.handle("bd_fetch", {"url": "https://geizhals.at/x"}, token="T", post=s.post, blocked=lambda h: 600 if h == "geizhals.at" else 0)
    assert code == 429 and "cooldown" in out["error"] and s.reqs == []
    assert bd.handle("bd_fetch", {"url": "https://shop.example/x"}, token="T", post=s.post, blocked=lambda h: 0)[0] == 200


def test_bridge_needs_consent_for_brightdata_and_unknown_args_are_dropped():
    assert mgd_browser.check("bd_search", {"query": "x"}, hosts={})[1] is not None
    assert mgd_browser.check("bd_search", {"query": "x"}, hosts={"brightdata": "read"})[1] is None
    s = Server()
    bd.handle("bd_search", {"query": "x", "evil": "1"}, token="T", post=s.post)
    assert "evil" not in s.reqs[-1][2]["params"]["arguments"]
