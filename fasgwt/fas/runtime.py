"""Pure shadow interpreter. Each successful call returns a new JSON state and a receipt."""
from __future__ import annotations

import hashlib
import re
from copy import deepcopy
from pathlib import Path

from .language import ALL_CAPS, BOOK_HASH, CONCEPTS, FASError, canonical, digest, requirements, resolve

MAX_STEPS, MAX_HISTORY = 4096, 4096
_source = Path(__file__).parent
ENGINE_HASH = digest({n: hashlib.sha256((_source / n).read_bytes()).hexdigest()
                      for n in ("language.py", "runtime.py")})


def demo_state(status="fail"):
    return {"revision": "r2", "verified": ["r1"],
            "test": {"id": "test-17", "revision": "r2", "status": status},
            "heard": None, "memory": {}, "failures": [], "outbox": []}


def _id(value):
    return type(value) is str and re.fullmatch(r"[A-Za-z0-9_.:-]{1,96}", value) is not None


def _ref(value):
    return type(value) is int and 0 <= value < len(CONCEPTS)


def validate_state(s):
    fields = {"revision", "verified", "test", "heard", "memory", "failures", "outbox"}
    if type(s) is not dict or s.keys() != fields or not _id(s["revision"]):
        raise FASError("Ungültiges Zustandsschema oder ungültige Revision.")
    t = s["test"]
    if (type(t) is not dict or t.keys() != {"id", "revision", "status"}
            or not _id(t["id"]) or not _id(t["revision"]) or t["status"] not in ("pass", "fail", "unknown")):
        raise FASError("Ungültige Testbeobachtung.")
    if s["heard"] is not None and not _ref(s["heard"]):
        raise FASError("Unbekannte empfangene Konzeptreferenz.")
    for name in ("verified", "failures", "outbox"):
        if type(s[name]) is not list or len(s[name]) > MAX_HISTORY:
            raise FASError(f"Ungültige oder zu lange Liste: {name}")
    if not all(_id(r) for r in s["verified"]) or len(set(s["verified"])) != len(s["verified"]):
        raise FASError("Verifizierte Revisionen müssen eindeutige IDs sein.")
    if not all(_ref(r) for r in s["outbox"]):
        raise FASError("Ungültige Referenz im Postausgang.")
    if type(s["memory"]) is not dict or len(s["memory"]) > len(CONCEPTS) or not all(
        k in CONCEPTS and _id(v) for k, v in s["memory"].items()
    ):
        raise FASError("Ungültige Konzeptbelege.")
    for f in s["failures"]:
        if type(f) is not dict or f.keys() != {"id", "revision"} or not _id(f["id"]) or not _id(f["revision"]):
            raise FASError("Ungültiger Fehlerbeleg.")


def _grants(values):
    if not isinstance(values, (list, tuple, set, frozenset)) or not all(type(v) is str for v in values):
        raise FASError("Capabilities müssen als Sammlung von Namen übergeben werden.")
    result = frozenset(values)
    if not result <= ALL_CAPS:
        raise FASError("Unbekannte Capabilities: " + ", ".join(sorted(result - ALL_CAPS)))
    return result


class _Run:
    def __init__(self, state, limit):
        self.s = deepcopy(state)
        self.limit = limit
        self.steps = 0
        self.events = []

    def tick(self):
        self.steps += 1
        if self.steps > self.limit:
            raise FASError("Schrittbudget erschöpft. Der gesamte Lauf wurde verworfen.")

    def pred(self, node):
        self.tick()
        name, args, s = node.op, node.args, self.s
        if name == "FAILED":
            return s["test"]["status"] == "fail"
        if name == "PASSED":
            return s["test"]["status"] == "pass"
        if name == "HAS_VERIFIED":
            return bool(s["verified"])
        if name == "KNOWN":
            return CONCEPTS[args[0]] in s["memory"]
        if name == "HEARD":
            return args[0] == s["heard"]
        if name == "NOT":
            return not self.pred(args[0])
        if name == "AND":
            return self.pred(args[0]) and self.pred(args[1])
        if name == "OR":
            return self.pred(args[0]) or self.pred(args[1])
        raise FASError("Nicht implementiertes Prädikat.")

    def action(self, node):
        name, s, obs = node.op, self.s, self.s["test"]
        event = {"op": name}
        if name == "RESTORE":
            if not s["verified"]:
                raise FASError("Kein verifizierter Checkpoint vorhanden.")
            s["revision"] = s["verified"][-1]
            event["revision"] = s["revision"]
        elif name == "RECORD_FAILURE":
            if obs["status"] != "fail":
                raise FASError("RECORD_FAILURE benötigt einen fehlgeschlagenen Test.")
            evidence = {"id": obs["id"], "revision": obs["revision"]}
            if evidence not in s["failures"]:
                s["failures"].append(evidence)
            event.update(evidence)
        elif name == "CHECKPOINT":
            if obs["status"] != "pass" or obs["revision"] != s["revision"]:
                raise FASError("CHECKPOINT benötigt einen bestandenen Test der aktuellen Revision.")
            verified = s["verified"]
            if s["revision"] in verified:
                verified.remove(s["revision"])
            verified.append(s["revision"])
            event.update(revision=s["revision"], evidence=obs["id"])
        elif name in ("SAY", "RECALL", "REMEMBER"):
            ref = node.args[0]
            concept = CONCEPTS[ref]
            event.update(ref=ref, concept=concept)
            if name == "SAY":
                s["outbox"].append(ref)
            elif name == "REMEMBER":
                s["memory"][concept] = obs["id"]
                event["evidence"] = obs["id"]
            else:
                event["evidence"] = s["memory"].get(concept)
        elif name != "SKIP":
            raise FASError("Nicht implementierte Aktion.")
        self.events.append(event)

    def block(self, nodes):
        for node in nodes:
            self.tick()
            if node.op in ("IF", "IF_TEST_FAIL"):
                choice = self.pred(node.args[0]) if node.op == "IF" else self.s["test"]["status"] == "fail"
                self.events.append({"op": node.op, "taken": choice})
                self.block(node.body if choice else node.other)
            elif node.op == "REPEAT":
                count = node.args[0]
                self.events.append({"op": "REPEAT", "count": count})
                for _ in range(count):
                    self.block(node.body)
            else:
                self.action(node)


def run(message, state, *, allow=(), budget=MAX_STEPS):
    """Apply a version-pinned packet to a private copy. Any exception discards that copy."""
    nodes = resolve(message)
    validate_state(state)
    grants = _grants(allow)
    missing = requirements(nodes) - grants
    if missing:
        raise FASError("Fehlende Capabilities: " + ", ".join(sorted(missing)))
    if type(budget) is not int or not 1 <= budget <= MAX_STEPS:
        raise FASError("Ungültiges Schrittbudget.")
    execution = _Run(state, budget)
    execution.block(nodes)
    validate_state(execution.s)
    receipt = {"schema": "fas.shadow.receipt/1", "namespace": message["namespace"],
               "version": message["version"], "engine_sha256": ENGINE_HASH,
               "book_sha256": BOOK_HASH, "wire_sha256": message["wire_sha256"],
               "ast_sha256": message["ast_sha256"], "before_sha256": digest(state),
               "after_sha256": digest(execution.s), "capabilities": sorted(grants),
               "evidence": state["test"]["id"], "budget": budget, "steps": execution.steps,
               "events": execution.events}
    receipt["receipt_sha256"] = digest(receipt)
    return {"state": execution.s, "receipt": receipt}


def replay(message, initial_state, receipt, *, allow=()):
    """The caller supplies its own grants; data in a receipt never grants capabilities."""
    if type(receipt) is not dict:
        raise FASError("Receipt muss ein JSON-Objekt sein.")
    result = run(message, initial_state, allow=allow, budget=receipt.get("budget"))
    if canonical(result["receipt"]) != canonical(receipt):
        raise FASError("Replay weicht vom vorgelegten Receipt ab.")
    return result
