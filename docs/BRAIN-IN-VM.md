# Omni brain inside the VM

The API-OMNI-BRAIN (omnipool) runs **in the guest** on `127.0.0.1:8799` (`mgd-omni.service`), started with the VM. Provider keys live in the guest. The host brain is no longer forwarded to the VM.
Stays outside: the host immune entity (`mgd-immune-host.service`, outer smallH, uses the host's own brain) and the host's `api-omni-brain.service` (untouched).

## Moving parts
| What | Where |
|---|---|
| Brain source (own local git repo, not pushed) | `~/repos/github_all/poolbrain` (`build.sh` -> reproducible `dist/API-OMNI-BRAIN.pyz`, tests inside the package) |
| Shipped build + its commit/sha | `poolbrain/API-OMNI-BRAIN.pyz`, `poolbrain/SOURCE` |
| Guest unit / init / boot self-test | `guest/mgd-omni.service`, `guest/opt/mgd/mgd_omni_init.py`, `guest/mgd-omni-selftest.service`, `mgd_omni_selftest.py` |
| Keys | `/opt/mgd/secret/brain-keys.env` (0600 root, dir 0700). Written by `tools/brainvm-install.py` from `~/.config/omni-brain/keys.env`: only slots of providers listed in `host/egress-allow.txt`, never `GROQ_API_KEY`/`GROQ2_API_KEY`. Names + 8-char hashes are printed, never values. |
| HTTPS egress | the guest has no internet (`restrict=on` stays). `sync/mgd_egress.py` (host) is an allowlist-only CONNECT proxy at guest `10.0.2.100:8870` (guestfwd, like `bin/mgd-omni-conn`): exact hostnames from `host/egress-allow.txt` (editable at runtime), port 443, only globally routable addresses, 64 tunnels, hosts-only JSON log (`$RUN/egress.log`), no keys. |
| CA certificates | the image ships none; `guest/opt/mgd/ca-bundle.crt` (copy of the host's public bundle) goes to `/opt/mgd/ca-bundle.crt` and the units set `SSL_CERT_FILE`. Without it every provider TLS handshake fails although CONNECT answers 200 (found 2026-12-15). Verification stays on. |
| Client key | the key the guest tools already hold (`/home/mg/.secret/omni.key`) is pinned in the brain's settings, so nothing changes for the GUI, `claude`, `mgd-web`. |
| Launcher | `bin/mgd up` skips the host brain + the 8799 guestfwd when `$MGD_HOME/brain-in-vm.on` exists (the installer creates it), and starts the egress proxy. |
| Persistence | brain state (catalogue, settings) lives on `brain.img` (`/home/mg/.brain/omnipool`), so the first-probe wait happens once. |

OmniSearch (`mgd_omnisearch.py`, host bridge 8865) is unchanged; `mgd-web` goes through the in-VM brain and so through the proxy.
Open conflict to decide: `mgd-claudecode-relay.service` (host, 8880, paid claude CLI route) keeps its "keys stay on the host" design.

## Local models and modes
Any OpenAI-compatible server (llama-server, Ollama, vLLM), chat or embedding, on a loopback/private address, registered in the brain UI (tab Settings -> Local models) or
`POST /api/settings {"lokal": {"add": {"id","url","model","art"}}}`. No model or binary is bundled.
Modes (`lokal.modus`): `pool` (default) | `pool+lokal` (pool first, local on failure and for simple chat) | `lokal` (local only: nothing leaves the VM, no provider key touched, no silent pool fallback).
Per request the model name overrides: `local/<id>`, `omnipool-local`, `omnipool-plus-local`. Embeddings: `/v1/embeddings` (local-only in `lokal`, local fallback in `pool+lokal`).

## Update path
1. change the brain in `~/repos/github_all/poolbrain`, commit; 2. `tools/update-poolbrain.sh` (tests, reproducible build, copies the pyz, writes `poolbrain/SOURCE`);
3. commit here; 4. `bin/mgd down && python3 tools/brainvm-install.py --pyz-only && bin/mgd up`. A hot update into a running guest is not built.

## Install, test, rollback
- Test on copies: `tools/brainvm-testvm.sh prep|up|down|log` (uses `~/mgd-test*`; set `MGD_TEST_HOME`), then `MGD_HOME=<test home> python3 tools/brainvm-install.py --image <copy> --keys-src <file>`.
- Live: stop the VM (`bin/mgd down`), `python3 tools/brainvm-install.py`, `bin/mgd up`. Backup + `ROLLBACK.sh` in `$MGD_HOME/backups/patch-<ts>-brainvm/` (also removes the marker; the pre-change rootfs copy is `$MGD_HOME/backups/rootfs-mgd.pre-brainvm-20261215.img`).
- Gates: `GATES-BRAINVM.md`; leak check `tools/brainvm-leakcheck.py`; rollback proof `tools/brainvm-rollback-check.sh`.
- Boot self-test lines go to the serial console and the brain disk: `MGD-OMNI-SELFTEST ...` (`bin/mgd selftest` shows them).
- Fresh brain: the first provider probe takes minutes; the planner probes every minute until 3 chat models have evidence. In a 3 GB VM the busy thresholds are lowered by env (`OMNIPOOL_BUSY_MEM_GB`, `OMNIPOOL_BUSY_LOAD`).

## Boot self-test checks (`MGD-OMNI-SELFTEST`)
models, no-host-brain, egress-deny, egress-allow, tls (certificate-verified handshake through the proxy), model-call (retried up to 600 s on 503 and on connection errors), info brain-restarts (systemd NRestarts), DONE pass=6 fail=0.

## Traps found while building this
- Key probe without User-Agent: Groq/Cloudflare answers 403, the key warden rested valid keys for an hour (fixed in poolbrain 83f56f2).
- `tests/t_immune.sh` (and `tests/lib.sh` cleanup) run `mgd down`/`mgd up` on the LIVE `~/mgd`: never run them while the live VM is wanted.
- `bin/mgd`: the guest side of the egress forward is fixed at 8870; only the host port is configurable (`MGD_EGRESS_PORT`).
- Launcher test on a copy: `MGD_HOME=~/mgd-test-brainvm MGD_GUI_PORT=18861 MGD_EGRESS_PORT=18870 MGD_BROWSER_PORT=18865 MGD_PHONE_PORT=18864 MGD_MB_PORT=18863 MGD_OMNI_PORT=18899 bin/mgd up`.
- Rollback proof must start from the pre-brain image (`tools/brainvm-rollback-check.sh <pre-brain image>`), not from an already patched copy.
