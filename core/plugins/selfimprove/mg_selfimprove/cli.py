"""python3 -m mg_selfimprove status | metrics | run-once --suite CMD   (exit 0 ok, 2 usage, 5 mode off)"""
import json
import os
import sys
import tempfile

from mg_selfimprove import metrics, store


def mode_on() -> bool:
    return os.environ.get("MG_SELFIMPROVE", "").strip().lower() == "shadow"


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    if not a or a[0] not in ("status", "metrics", "run-once"):
        print(__doc__)
        return 2
    con = store.connect()
    if a[0] == "status":
        print(json.dumps({"mode": "shadow" if mode_on() else "off", "db": store.default_path(), "tasks": store.counts(con)}))
        return 0
    if a[0] == "metrics":
        print(json.dumps(metrics.summarize(store.outcomes(con)), indent=1))
        return 0
    if not mode_on():
        print("mode off (set MG_SELFIMPROVE=shadow)")
        return 5
    if "--suite" not in a or a.index("--suite") + 1 >= len(a):
        print("run-once needs --suite CMD")
        return 2
    suite = a[a.index("--suite") + 1]
    from mg_selfimprove import adapters
    from mg_selfimprove.shadow import run_shadow
    task = store.next_queued(con)
    if task is None:
        print("queue empty")
        return 0
    ok, why, texts = adapters.screen(task["files"])
    if not ok:  # nothing leaves the machine for this task
        store.set_status(con, task["id"], "skipped")
        store.event(con, "skipped", why)
        print("skipped:", why)
        return 0
    store.set_status(con, task["id"], "running")
    with tempfile.TemporaryDirectory(prefix="si-work-") as work:
        status = run_shadow(con, task, adapters.make_proposer(texts), adapters.verifier, suite, work)
    print(status)
    return 0


if __name__ == "__main__":
    sys.exit(main())
