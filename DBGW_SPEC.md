# DB gateway (guest) + client (host) - spec
Goal: host services use the Machine God VM's unified.db through a narrow HTTP gateway, with safe fallback. Stdlib only (python3, sqlite3, http.server, urllib, json, hmac).

## guest/opt/mgd/mgd_dbgw.py
- ThreadingHTTPServer, port env MGD_DBGW_PORT default 8852, bind 0.0.0.0 inside guest (qemu hostfwd restricts exposure to host 127.0.0.1).
- DB path = same logic as mgd-gui.py unified_db_path() (env MGD_UNIFIED_DB else /home/mg/.brain/agentzero/unified.db); open per request, WAL, busy_timeout 5000, isolation_level None.
- Auth: header `Authorization: Bearer <token>`; token read from env MGD_DBGW_KEY_FILE (default /home/mg/.secret/dbgw.key); constant-time compare (hmac.compare_digest); no key file -> every request 503. Never log the token or SQL parameters, log only method, path, status, row count, ms.
- GET /health -> {"ok":true,"tables":N,"wal":true} (needs auth).
- POST /q body {"sql": str, "params": list|[], "write": bool}. Exactly ONE statement (reject if sqlite3.complete_statement shows trailing content or ';' + more). Allowlist by first keyword: read: SELECT, WITH(select only), PRAGMA table_info/table_xinfo/index_list/foreign_key_list only; write (needs "write":true): INSERT, UPDATE, DELETE, REPLACE, CREATE TABLE IF NOT EXISTS, CREATE INDEX IF NOT EXISTS. Reject: DROP, ALTER, ATTACH, DETACH, VACUUM, load_extension, PRAGMA writes, any `sqlite_master` writes, any statement mentioning a PRIVATE table (list in code, same as the merge exclusion: free_token_calls vault_uebersicht vault_ereignis kb_konto kb_zugang bank_events p2p_alerts p2p_events p2p_orders p2p_recon phone_link_log phone_retina_text f2_retina_welt_event f2_retina_obs f2_retina_geschehen star_telegram_nachricht f2_chatgpt_organ_message f2_chatgpt_organ_run, plus names containing token secret password apikey vault credential).
- Use sqlite3 authorizer callback as the real enforcement (deny ATTACH/DETACH/PRAGMA-write/DROP/ALTER/FUNCTION load_extension and reads of private tables); the keyword check is only the first filter.
- Response {"ok":true,"cols":[...],"rows":[[...]],"n":int,"rowcount":int,"last_id":int|null} ; max 5000 rows and 4 MB (truncate flag "truncated":true); blobs base64 as {"$b64":...}. Errors {"ok":false,"error":"<class>: <short msg>"} with 400/401/403/413/500, never a traceback.
- Request body max 4 MB; per-request statement timeout 10 s via progress handler.
- POST /batch body {"stmts":[{sql,params,write}...]} runs in ONE transaction (BEGIN IMMEDIATE ... COMMIT, rollback on first error), max 200 stmts.

## host client: sync/mgd_dbclient.py (importable module + CLI)
- connect(url=env MGD_DBGW_URL default http://127.0.0.1:8853, key_file=env MGD_DBGW_KEY default ~/.config/frank_vault/mgd_dbgw.key, fallback_db=env path default ~/.local/share/agentzero/unified.db).
- Class Conn with execute(sql, params=()) -> Cursor-like (fetchall/fetchone/rowcount/lastrowid/description) and executemany, commit() no-op, same call style as sqlite3 so callers change one line.
- If the gateway is unreachable (timeout 2 s, refused): READS fall back to the local fallback_db read-only (mode=ro URI) and set conn.degraded=True; WRITES are appended to a spool file (jsonl, mode 600, env MGD_DBGW_SPOOL default ~/.local/share/mgd-dbclient/spool.jsonl) and replayed in order on the next successful connection via /batch; replay is idempotent-safe (each entry has uuid; client keeps replayed ids file). Never silently drop a write; never write to the fallback db.
- CLI: `mgd_dbclient.py ping|query "SQL"|replay|status`.

## tests: guest/opt/mgd/test_mgd_dbgw.py (unittest, stdlib, temp DB, server on port 0 in a thread; no network beyond 127.0.0.1)
Cover: no token 401, wrong token 401, no key file 503, health ok, select roundtrip, write roundtrip with write:true, write without flag 403, DROP/ALTER/ATTACH/VACUUM rejected, two statements rejected, private table read rejected (even via subselect/CTE/alias), load_extension rejected, PRAGMA writable rejected, row cap truncated flag, oversized body 413, batch rollback on error, error responses contain no traceback, token never in server log output; client: fallback read when gateway down + degraded flag, write spooled when down and replayed once when up, replay not duplicated, spool file mode 600.
Run: python3 -m unittest guest/opt/mgd/test_mgd_dbgw.py (client tests may live in sync/test_mgd_dbclient.py).
Also: systemd unit guest/opt/mgd/systemd? follow how mgd-gui is started in the guest (look at existing unit/rc files) and add mgd-dbgw next to it, DISABLED unless /home/mg/.secret/dbgw.key exists. Add hostfwd 127.0.0.1:8853->8852 to bin/mgd qemu args as a clearly commented single line, and a CHANGELOG/README note. Do not run mgd up/down, do not touch ~/mgd or the host DB.
