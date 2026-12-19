#!/usr/bin/env python3
"""mgd_db_mirror: read-only mirror of the VM unified.db for host shell tools and the EntityOS container (they only READ; every write goes over the bridge).

  mgd-db-mirror [--target FILE] [--backup-dir DIR] [--url URL] [--token-file F]

Takes a consistent snapshot through the bridge (Backup API in the VM, sha256 + integrity verified by the client), converts the COPY to journal_mode=DELETE
(no -wal/-shm needed by readers; a stale WAL beside a replaced file would be dangerous), makes it 0444 and replaces TARGET with an atomic rename (new inode).
Default TARGET ~/.local/share/mgd-db-mirror/unified.db. The live host path (/var/lib/entityos/data/unified.db or the agentzero symlink) is refused unless
MGD_MIRROR_ALLOW_LIVE=1 AND the flag file ~/mgd/db/HOST_DB_STILLGELEGT (set by sync/mgd-cutover-umschalten when it freezes the host DB; the 30-minute timer unit has the same condition). Bridge down / snapshot fails: exit 1, the old mirror stays.
--backup-dir additionally keeps ONE copy per day (unified-YYYY-MM-DD.db, 0400, never overwritten, never deleted here): the replacement for the stopped host snapshot timers.
Container: it sees the directory /var/lib/entityos/data as /var/lib/entityos (nspawn bind); a mirror written to that directory (cutover target) is readable there unchanged, nothing in the container is touched.
Prints MIRROR_OK <bytes> <sha256[:12]> <target> on success."""
import argparse
import datetime
import json
import os
import sqlite3
import sys
import shutil
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_dbclient as C  # noqa: E402

LIVE_PATHS = ("/var/lib/entityos/data/unified.db", "/var/lib/entityos/unified.db", os.path.expanduser("~/.local/share/agentzero/unified.db"))
DEFAULT_TARGET = os.path.expanduser("~/.local/share/mgd-db-mirror/unified.db")


def is_live(path):
    ap, rp = os.path.abspath(path), os.path.realpath(path)
    return any(ap == os.path.abspath(p) or rp == os.path.realpath(p) for p in LIVE_PATHS)


def mirror(target=DEFAULT_TARGET, url=None, token_file=None, backup_dir=None):
    target = os.path.abspath(os.path.expanduser(target))
    if is_live(target):
        flag = os.environ.get("MGD_MIRROR_FROZEN_FLAG", os.path.expanduser("~/mgd/db/HOST_DB_STILLGELEGT"))
        if os.environ.get("MGD_MIRROR_ALLOW_LIVE") != "1":
            raise SystemExit("refusing: target is the live host DB path (MGD_MIRROR_ALLOW_LIVE=1 only inside/after the cutover)")
        if not os.path.exists(flag):
            raise SystemExit("refusing: the host DB is not frozen (%s missing): the cutover has not happened, the live DB must not be replaced" % flag)
    d = os.path.dirname(target)
    os.makedirs(d, mode=0o755, exist_ok=True)
    if token_file:
        os.environ["MGD_DB_BRIDGE_TOKEN_FILE"] = token_file
    url = url or os.environ.get("MGD_DB_BRIDGE_URL", "http://127.0.0.1:8871")
    tmpdir = tempfile.mkdtemp(prefix=".mirror-", dir=d)
    os.chmod(tmpdir, 0o700)
    snap = os.path.join(tmpdir, "snap.db")
    try:
        info = C.Connection(None, url=url).snapshot(snap)
        c = sqlite3.connect(snap)
        try:
            if c.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise sqlite3.DatabaseError("quick_check failed on the snapshot")
            c.execute("PRAGMA journal_mode=DELETE")
            n = c.execute("SELECT count(*) FROM sqlite_master").fetchone()[0]
        finally:
            c.close()
        if backup_dir:
            bd = os.path.expanduser(backup_dir)
            os.makedirs(bd, mode=0o700, exist_ok=True)
            dest = os.path.join(bd, "unified-%s.db" % datetime.date.today().isoformat())
            if not os.path.exists(dest):
                shutil.copy2(snap, dest + ".part")
                os.chmod(dest + ".part", 0o400)
                os.replace(dest + ".part", dest)
        os.chmod(snap, 0o444)
        for side in ("-wal", "-journal"):                  # a non-empty WAL/journal of the OLD file next to the new one would be replayed into it; -shm is harmless (the mirror is rollback mode)
            sp = target + side
            if os.path.exists(sp) and os.path.getsize(sp) > 0:
                raise SystemExit("refusing: %s is not empty (an old writer left data); not replacing" % sp)
        os.replace(snap, target)
        meta = dict(ts=int(time.time()), sha256_snapshot=info["sha256"], bytes=os.path.getsize(target), objects=n)
        mp = os.path.join(d, ".mirror.json")
        with open(mp + ".tmp", "w") as f:
            json.dump(meta, f)
        os.replace(mp + ".tmp", mp)
        return dict(info, target=target, bytes=meta["bytes"])
    finally:
        for f in os.listdir(tmpdir):
            os.remove(os.path.join(tmpdir, f))
        os.rmdir(tmpdir)


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument("--target", default=DEFAULT_TARGET)
    a.add_argument("--backup-dir")
    a.add_argument("--url")
    a.add_argument("--token-file")
    o = a.parse_args(argv)
    try:
        r = mirror(o.target, o.url, o.token_file, o.backup_dir)
    except SystemExit:
        raise
    except Exception as e:
        print("MIRROR_FAIL %s: %s" % (type(e).__name__, e), file=sys.stderr)
        return 1
    print("MIRROR_OK %d %s %s" % (r["bytes"], r["sha256"][:12], r["target"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
