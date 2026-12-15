"""Console interface for the FAS Claycode 3 reference implementation."""
import argparse
import json
import sys
from pathlib import Path

from . import BOOK_HASH, PILOT, REFERENCE, VERSION, FASError, assemble, demo_state, disassemble, packet, replay, run
from .language import ALL_CAPS, OPS, CONCEPTS, decode, load_json, requirements
from .runtime import MAX_STEPS


def read_file(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(2_000_001)
    if len(raw) > 2_000_000:
        raise FASError("Datei größer als 2 MB.")
    return raw.decode("utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m fas", description="FAS Claycode 3 · ternäre Agentensprache")
    sub = parser.add_subparsers(dest="cmd", required=True)
    encode = sub.add_parser("encode", help="Lesefassung aus einer Datei übersetzen")
    encode.add_argument("source", type=Path)
    encode.add_argument("--packet", action="store_true", help="Versionsgebundenes JSON ausgeben")
    decode_cmd = sub.add_parser("decode", help="Wire-String als lesbare Anweisungen anzeigen")
    decode_cmd.add_argument("wire")
    demo = sub.add_parser("demo", help="Originales FES-001-Programm ausführen")
    demo.add_argument("--test", choices=("fail", "pass", "unknown"), default="fail")
    sub.add_parser("vocab", help="Codebuch und Referenzen anzeigen")
    for name in ("run", "replay"):
        cmd = sub.add_parser(name, help="Shadow-Lauf" if name == "run" else "Receipt erneut auswerten")
        cmd.add_argument("packet", type=Path)
        cmd.add_argument("state", type=Path)
        cmd.add_argument("--allow", action="append", choices=sorted(ALL_CAPS), default=[])
        if name == "run":
            cmd.add_argument("--budget", type=int, default=MAX_STEPS)
        else:
            cmd.add_argument("receipt", type=Path, help="Receipt allein oder vollständige run-Ausgabe")
    opts = parser.parse_args(argv)
    try:
        if opts.cmd == "demo":
            value = run(packet(PILOT), demo_state(opts.test), allow=["checkpoint.restore", "memory.write"])
            value = {"wire": PILOT, "english": REFERENCE, **value}
        elif opts.cmd == "encode":
            wire = assemble(read_file(opts.source))
            value = packet(wire) if opts.packet else wire
        elif opts.cmd == "decode":
            value = {"source": disassemble(opts.wire), "capabilities": sorted(requirements(decode(opts.wire)))}
            if opts.wire == PILOT:
                value["english"] = REFERENCE
        elif opts.cmd == "vocab":
            value = {"version": VERSION, "book_sha256": BOOK_HASH, "concepts": dict(enumerate(CONCEPTS)),
                     "ops": {c: {"name": o.name, "kind": o.kind, "args": o.args, "cap": o.cap}
                             for c, o in OPS.items()}}
        else:
            msg, state = load_json(read_file(opts.packet)), load_json(read_file(opts.state))
            if opts.cmd == "run":
                value = run(msg, state, allow=opts.allow, budget=opts.budget)
            else:
                receipt = load_json(read_file(opts.receipt))
                if isinstance(receipt, dict) and "receipt" in receipt:
                    receipt = receipt["receipt"]
                value = replay(msg, state, receipt, allow=opts.allow)
        print(value if isinstance(value, str) else json.dumps(value, indent=2, ensure_ascii=False))
    except (FASError, OSError, UnicodeError) as error:
        print(f"FAS-Fehler: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
