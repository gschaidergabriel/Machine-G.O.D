"""Room model for human-like turn taking (stdlib only)."""
import random
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any


@dataclass
class Person:
    id: str
    pos: tuple
    speaking: bool
    gaze_at_screen: bool


@dataclass
class Utterance:
    speaker: str
    text: str
    source: str


class Room:
    def __init__(
        self,
        names: tuple = ("frank", "frankenstein", "machine god"),
        pause_ms: int = 700,
        init_every_ms: int = 1200000,
        seed: int = 1,
    ):
        self.names = tuple(n.lower() for n in names)
        self.pause_ms = pause_ms
        self.init_every_ms = init_every_ms
        self.rng = random.Random(seed)

        self.last_update_ms: int = 0
        self.last_utterance: Optional[Utterance] = None
        self.last_utterance_time: int = 0
        self.people: List[Person] = []
        self.pending_question_for: Optional[str] = None
        self.last_initiated_ms: int = -init_every_ms
        self.initiative_enabled: bool = True
        self.last_addressee: Optional[str] = None

    def update(self, frame: Dict[str, Any]) -> None:
        self.last_update_ms = frame["t"]
        self.people = [
            Person(p["id"], tuple(p["pos"]), p["speaking"], p.get("gaze_at_screen", False))
            for p in frame.get("people", [])
        ]
        utt = frame.get("utterance")
        if utt:
            self.last_utterance = Utterance(utt["speaker"], utt["text"], utt.get("source", "room"))
            self.last_utterance_time = frame["t"]

    def ask(self, pid: str) -> None:
        self.pending_question_for = pid

    def decide(self, now_ms: int, urgent: bool = False) -> Dict[str, Any]:
        if urgent:
            return {"action": "speak", "target": None, "why": "safety interjection"}

        if not self.people:
            return {"action": "silent", "target": None, "why": "no people"}

        someone_speaking_to_room = any(p.speaking and p.gaze_at_screen for p in self.people)
        if someone_speaking_to_room:
            return {"action": "wait", "target": None, "why": "someone speaking to room"}

        if not self.last_utterance:
            return {"action": "silent", "target": None, "why": "no utterance"}

        if self.last_utterance.source == "media":
            return {"action": "silent", "target": None, "why": "media source"}

        pause_elapsed = now_ms - self.last_utterance_time
        if pause_elapsed < self.pause_ms:
            return {"action": "wait", "target": None, "why": f"pause {pause_elapsed}ms < {self.pause_ms}ms"}

        speaker = self.last_utterance.speaker
        text = self.last_utterance.text.lower()

        speaker_person = next((p for p in self.people if p.id == speaker), None)

        addressed_by_name = any(name in text for name in self.names)
        speaker_gazing = speaker_person and speaker_person.gaze_at_screen
        pending_answer = self.pending_question_for == speaker

        if addressed_by_name or speaker_gazing or pending_answer:
            self.last_addressee = speaker
            if pending_answer:
                self.pending_question_for = None
            return {"action": "speak", "target": speaker, "why": "addressed"}

        return {"action": "silent", "target": None, "why": "not addressed"}

    def gaze(self, now_ms: int) -> Dict[str, Any]:
        if not self.people:
            x = self.rng.uniform(-1, 1)
            y = self.rng.uniform(-1, 1)
            return {"mode": "idle", "target": None, "x": x, "y": y}

        speakers = [p for p in self.people if p.speaking]
        if speakers:
            sp = speakers[0]
            return {"mode": "speaker", "target": sp.id, "x": sp.pos[0], "y": sp.pos[1]}

        if self.last_addressee:
            addr = next((p for p in self.people if p.id == self.last_addressee), None)
            if addr:
                return {"mode": "addressee", "target": addr.id, "x": addr.pos[0], "y": addr.pos[1]}

        gazers = [p for p in self.people if p.gaze_at_screen]
        if gazers:
            g = gazers[0]
            return {"mode": "addressee", "target": g.id, "x": g.pos[0], "y": g.pos[1]}

        x = self.rng.uniform(-1, 1)
        y = self.rng.uniform(-1, 1)
        return {"mode": "idle", "target": None, "x": x, "y": y}

    def plan_address(self, pid: str) -> List[Dict[str, Any]]:
        return [{"step": "gaze", "target": pid}, {"step": "name", "target": pid}]

    def may_initiate(self, now_ms: int) -> bool:
        if not self.initiative_enabled:
            return False

        if not self.people:
            return False

        if any(p.speaking for p in self.people):
            return False

        if now_ms - self.last_initiated_ms < self.init_every_ms:
            return False

        return True

    def mark_initiated(self, now_ms: int) -> None:
        self.last_initiated_ms = now_ms

    def set_initiative(self, enabled: bool) -> None:
        self.initiative_enabled = enabled
