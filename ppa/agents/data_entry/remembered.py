"""What the model already answered for this deal, line by line.

A re-run (after an answer, a mapping change or an edit) reads the same files again. Asking the model again
for lines it has already placed costs time and money, and it may answer differently, so a line nobody touched
would move. Each answer is kept under a key made of everything the model was shown for that line (table,
label, heading, neighbours, figures, the prompt): when any of it changes, the line is asked again.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

FILE = "model_answers.json"          # in the deal's run folder (gitignored with the rest of data/)


class Remembered:
    def __init__(self, deal_dir: Path, prompt: Path, previous=()):
        self.path = deal_dir / FILE
        self.stamp = hashlib.sha256(prompt.read_bytes()).hexdigest()[:12] if prompt.exists() else ""
        self.data: dict[str, list] = {}
        self.reused = 0
        # deals run before answers were kept: take the model's placements from the last run's mapping log
        self.previous = {}
        if self.path.exists():
            try:
                self.data = json.loads(self.path.read_text(encoding="utf-8"))
            except ValueError:
                self.data = {}
        else:
            self.previous = {m.id: m for m in previous if m.method == "llm"}

    def key(self, scope: str, line: str) -> str:
        return hashlib.sha256("\n".join((self.stamp, scope, line)).encode("utf-8")).hexdigest()[:32]

    def get(self, key: str, row, allowed: set[str]) -> tuple | None:
        hit = self.data.get(key)
        if hit is None and (m := self.previous.get(row.key)) is not None and m.source_label == row.label and m.fsa_id:
            hit = [m.fsa_id, m.confidence, m.reasoning or ""]
            self.data[key] = hit
        if hit is None or hit[0] not in allowed:
            return None
        self.reused += 1
        return (hit[0], hit[1], hit[2], "llm")

    def put(self, key: str, answer: tuple) -> None:
        self.data[key] = list(answer[:3])

    def save(self) -> None:
        if not self.data:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=1), encoding="utf-8")
        tmp.replace(self.path)
