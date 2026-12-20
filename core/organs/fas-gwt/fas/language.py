"""Compiler and strict parser for FAS Claycode 3. All wire words have width 3."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from itertools import product
from pathlib import Path
from types import MappingProxyType


class FASError(ValueError):
    """Invalid source, packet, capability or shadow-state transition."""


def canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("ascii")


def digest(value) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def load_json(raw):
    def pairs(items):
        obj = {}
        for key, value in items:
            if key in obj:
                raise FASError("Doppeltes JSON-Feld: " + key)
            obj[key] = value
        return obj

    def invalid(value):
        raise FASError("Ungültige JSON-Zahl: " + value)

    try:
        return json.loads(raw, object_pairs_hook=pairs, parse_constant=invalid)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise FASError("Ungültiges JSON") from exc


BOOK_HASH = "4dde27daa0db65ca4cbdf718a52583f77fa8997012fbc486936384a313697568"
BOOK_BYTES = Path(__file__).with_name("codebook.json").read_bytes()
if hashlib.sha256(BOOK_BYTES).hexdigest() != BOOK_HASH:
    raise FASError("Das installierte Codebuch weicht vom Release ab.")
_book = load_json(BOOK_BYTES)
NAMESPACE = _book["namespace"]
VERSION = _book["version"]
CONCEPTS = tuple(_book["concepts"])
WORDS = tuple("".join(chars) for chars in product(_book["alphabet"], repeat=3))
SLOTS = MappingProxyType({word: index for index, word in enumerate(WORDS)})
FES_ENTRIES = tuple((row["code"], row["expansion"]) for row in _book["fes001"])
PILOT = "".join(word for word, _ in FES_ENTRIES)
REFERENCE = "".join(text for _, text in FES_ENTRIES)
MAX_WORDS, MAX_DEPTH = 1024, 24


@dataclass(frozen=True)
class Op:
    code: str
    name: str
    kind: str
    args: tuple[str, ...]
    cap: str | None


OPS = MappingProxyType({code: Op(code, row["name"], row["kind"], tuple(row["args"]), row["cap"])
                        for code, row in _book["ops"].items()})
BY_NAME = MappingProxyType({op.name: op for op in OPS.values()})
ALL_CAPS = frozenset(op.cap for op in OPS.values() if op.cap)
del _book


@dataclass(frozen=True)
class Node:
    op: str
    args: tuple = ()
    body: tuple[Node, ...] = ()
    other: tuple[Node, ...] = ()

    def tree(self):
        return [self.op, [arg.tree() if isinstance(arg, Node) else arg for arg in self.args],
                [n.tree() for n in self.body], [n.tree() for n in self.other]]


class Parser:
    def __init__(self, wire):
        if type(wire) is not str or not 0 < len(wire) <= 3 * MAX_WORDS:
            raise FASError(f"Programm muss 1 bis {MAX_WORDS} Wörter enthalten.")
        if len(wire) % 3 or re.fullmatch(r"[a.0]+", wire) is None:
            raise FASError("Das Wire-Format verlangt vollständige Tripel aus a, Punkt und 0.")
        self.words = tuple(wire[i:i + 3] for i in range(0, len(wire), 3))
        self.pos = 0

    def problem(self, reason):
        raise FASError(f"Wort {self.pos + 1}: {reason}")

    def peek(self):
        if self.pos == len(self.words):
            return None
        op = OPS.get(self.words[self.pos])
        if op is None:
            self.problem("reservierter Opcode " + self.words[self.pos])
        return op.name

    def take(self):
        name = self.peek()
        if name is None:
            self.problem("unerwartetes Programmende")
        self.pos += 1
        return BY_NAME[name]

    def argument(self, kind, depth):
        if kind == "condition":
            self.check_depth(depth)
            if self.peek() is None or BY_NAME[self.peek()].kind != "predicate":
                self.problem("Bedingung erwartet")
            op = self.take()
            return Node(op.name, tuple(self.argument(k, depth + 1) for k in op.args))
        if self.pos == len(self.words):
            self.problem(f"Operand vom Typ {kind} fehlt")
        value = SLOTS[self.words[self.pos]]
        self.pos += 1
        return value

    def check_depth(self, depth):
        if depth > MAX_DEPTH:
            self.problem(f"Verschachtelung über {MAX_DEPTH}")

    def block(self, depth):
        self.check_depth(depth)
        nodes = []
        while self.peek() not in (None, "ELSE", "END"):
            op = self.take()
            if op.kind not in ("action", "branch", "repeat"):
                raise FASError(f"Wort {self.pos}: {op.name} steht nicht an einer Anweisungsposition.")
            args = tuple(self.argument(k, depth + 1) for k in op.args)
            body = other = ()
            if op.kind in ("branch", "repeat"):
                body = self.block(depth + 1)
                if op.kind == "branch" and self.peek() == "ELSE":
                    self.take()
                    other = self.block(depth + 1)
                if self.peek() != "END":
                    self.problem(f"END für {op.name} erwartet")
                self.take()
            nodes.append(Node(op.name, args, body, other))
        if not nodes:
            self.problem("leerer Block (explizites SKIP möglich)")
        return tuple(nodes)

    def program(self):
        guard = self.peek() == "IF_TEST_FAIL"
        if guard:
            self.take()
        body = self.block(0)
        if self.peek() is not None:
            self.problem("Blockende ohne passenden Block")
        return (Node("IF_TEST_FAIL", body=body),) if guard else body


def decode(wire: str) -> tuple[Node, ...]:
    return Parser(wire).program()


def assemble(source: str) -> str:
    if type(source) is not str or len(source) > 65536:
        raise FASError("Ungültige oder zu lange Lesefassung.")
    lines = (line.partition("#")[0] for line in source.splitlines())
    words = []
    # Track literal operand types before lowering. A concept and its numeric value
    # have identical wire bytes, but only the correct literal type is legal in source.
    pending = []
    for token in " ".join(lines).split():
        expected = pending.pop() if pending else None
        if expected in ("ref", "count"):
            if expected == "ref":
                if not token.startswith("@"):
                    raise FASError("Konzept mit @ erwartet: " + token)
                token = token[1:]
                if token in CONCEPTS:
                    token = str(CONCEPTS.index(token))
            if re.fullmatch(r"0|[1-9][0-9]?", token) is None or int(token) >= len(WORDS):
                raise FASError("Ungültiger Operand (erlaubt 0 bis 26): " + token)
            words.append(WORDS[int(token)])
            continue
        op = BY_NAME.get(token)
        if op is None or (expected == "condition" and op.kind != "predicate"):
            raise FASError("Unbekanntes oder unerwartetes Sprachwort: " + token)
        words.append(op.code)
        pending.extend(reversed(op.args))
    if pending:
        raise FASError("Fehlender Operand: " + pending[-1])
    wire = "".join(words)
    decode(wire)
    return wire


def _head(node):
    parts = [node.op]
    for kind, arg in zip(BY_NAME[node.op].args, node.args):
        if kind == "condition":
            parts.append(_head(arg))
        elif kind == "ref":
            parts.append("@" + CONCEPTS[arg])
        else:
            parts.append(str(arg))
    return " ".join(parts)


def disassemble(wire: str) -> str:
    def lines(nodes, level):
        indent = "  " * level
        for n in nodes:
            yield indent + _head(n)
            yield from lines(n.body, level + 1)
            if n.other:
                yield indent + "ELSE"
                yield from lines(n.other, level + 1)
            if n.op in ("IF", "REPEAT"):
                yield indent + "END"
    return "\n".join(lines(decode(wire), 0))


def requirements(nodes):
    caps = set()
    for node in nodes:
        cap = BY_NAME[node.op].cap
        if cap:
            caps.add(cap)
        caps.update(requirements(a for a in node.args if isinstance(a, Node)))
        caps.update(requirements(node.body))
        caps.update(requirements(node.other))
    return caps


def _envelope(wire, nodes):
    return {"namespace": NAMESPACE, "version": VERSION, "book_sha256": BOOK_HASH,
            "wire": wire, "wire_sha256": hashlib.sha256(wire.encode("ascii")).hexdigest(),
            "ast_sha256": digest([n.tree() for n in nodes])}


def packet(wire: str) -> dict:
    return _envelope(wire, decode(wire))


def resolve(message: dict) -> tuple[Node, ...]:
    if type(message) is not dict or (message.get("namespace"), message.get("version"),
                                     message.get("book_sha256")) != (NAMESPACE, VERSION, BOOK_HASH):
        raise FASError("Namespace, Version oder Codebuch-Hash passt nicht.")
    wire = message.get("wire")
    nodes = decode(wire)
    if message != _envelope(wire, nodes):
        raise FASError("Nachrichtenfelder, Wire-Prüfsumme oder AST-Prüfsumme weichen ab.")
    return nodes
