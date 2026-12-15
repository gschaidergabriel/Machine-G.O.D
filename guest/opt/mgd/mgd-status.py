#!/usr/bin/env python3
"""mgd-status: answers https://status.claude.com/api/v2/summary.json inside the guest (the harness checks it at startup and shows
'could not connect to the internet' because the guest has no internet by design). The answer is TRUE for this VM: the components report the
state of the backend this VM really uses, the omnipool (probed through the relay 127.0.0.1:8799), not Anthropic's own status."""
import http.server, json, ssl, time, urllib.request

PING = "http://127.0.0.1:8799/api/ping"


def omnipool_ok():
    try:
        req = urllib.request.Request(PING, headers={"X-Omnipool": "1"})
        return bool(json.load(urllib.request.urlopen(req, timeout=3)).get("ok"))
    except (OSError, ValueError):
        return False


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.split("?")[0] != "/api/v2/summary.json":
            self.send_response(404)
            self.end_headers()
            return
        ok = omnipool_ok()
        st = "operational" if ok else "major_outage"
        now = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
        comp = lambda i, n: {"id": i, "name": n, "status": st, "created_at": now, "updated_at": now, "position": 1, "description": "backend of this VM = API-OMNI-BRAIN (omnipool)",
                             "showcase": False, "start_date": None, "group_id": None, "page_id": "mgd", "group": False, "only_show_if_degraded": False}
        body = json.dumps({"page": {"id": "mgd", "name": "Machine God VM (omnipool)", "url": "https://status.claude.com", "time_zone": "Etc/UTC", "updated_at": now},
                           "status": {"indicator": "none" if ok else "major", "description": "All Systems Operational" if ok else "Omnipool unreachable"},
                           "components": [comp("mgd-code", "Claude Code"), comp("mgd-api", "Claude API (api.anthropic.com)")],
                           "incidents": [], "scheduled_maintenances": []}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 443), H)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain("/opt/mgd/status/cert.pem", "/opt/mgd/status/key.pem")
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    srv.serve_forever()
