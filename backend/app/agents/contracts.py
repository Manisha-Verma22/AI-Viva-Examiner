"""The data that agents pass to each other.

Each agent has one job. It reads some of these objects and returns another
one. Which agent depends on which output is spelled out in supervisor.py.
"""

import re
from dataclasses import dataclass, field
from typing import Any, Optional

DIMENSIONS = ("knowledge", "depth", "communication", "problem_solving")
DIFFICULTIES = ("easy", "medium", "hard")

_STOP = {
    "the", "a", "an", "and", "or", "of", "to", "in", "is", "are", "what",
    "how", "why", "do", "does", "you", "your", "can", "for", "with", "on",
    "it", "that", "this", "be", "when", "would", "between", "explain",
    "describe", "difference", "which", "from", "have", "there", "their",
    "about", "into", "than", "then", "them", "they", "will", "also",
}


def clamp(value: float, low: int = 0, high: int = 10) -> int:
    return max(low, min(high, int(round(value))))


def keywords(text: str) -> set[str]:
    return {
        word
        for word in re.findall(r"[a-zA-Z]{4,}", text.lower())
        if word not in _STOP
    }


# ----------------------------- Inputs -----------------------------


@dataclass
class TurnSummary:
    question: str
    topic: str
    answer: str
    score: int
    max_score: int
    feedback: str


@dataclass
class VivaContext:
    subject: str
    department: str
    course: str
    semester: str
    duration_minutes: int
    question_limit: int
    material_text: Optional[str] = None
    # every question asked so far: (question text, topic)
    asked: list[tuple[str, str]] = field(default_factory=list)
    # answered turns only, oldest first
    history: list[TurnSummary] = field(default_factory=list)


# ----------------------------- Knowledge agent output -----------------------------


@dataclass
class Passage:
    id: int
    text: str


@dataclass
class KnowledgeBase:
    subject: str
    topics: list[str]
    passages: list[Passage]
    source: str  # "material" or "syllabus"

    def search(self, query: str, k: int = 3) -> list[Passage]:
        wanted = keywords(query)

        if not wanted or not self.passages:
            return []

        scored = [
            (len(wanted & keywords(passage.text)), passage)
            for passage in self.passages
        ]
        scored = [item for item in scored if item[0] > 0]
        scored.sort(key=lambda item: item[0], reverse=True)

        return [passage for _, passage in scored[:k]]


# ----------------------------- Planner agent output -----------------------------


@dataclass
class PlanSlot:
    topic: str
    difficulty: str
    focus: str = ""


@dataclass
class VivaPlan:
    slots: list[PlanSlot]
    cursor: int = 0
    source: str = "rules"

    def next_slot(self) -> PlanSlot:
        index = min(self.cursor, len(self.slots) - 1)
        self.cursor += 1
        return self.slots[index]

    def to_dict(self) -> dict[str, Any]:
        return {
            "slots": [slot.__dict__ for slot in self.slots],
            "cursor": self.cursor,
            "source": self.source,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "VivaPlan":
        return cls(
            slots=[PlanSlot(**slot) for slot in data["slots"]],
            cursor=int(data.get("cursor", 0)),
            source=data.get("source", "rules"),
        )


# ----------------------------- Evaluator / communication outputs -----------------------------


@dataclass
class Evaluation:
    score: int  # 0-10
    feedback: str
    dims: dict[str, int]
    concepts: list[str] = field(default_factory=list)
    misconceptions: list[str] = field(default_factory=list)
    max_score: int = 10
    source: str = "rules"


@dataclass
class CommunicationReport:
    words: int
    sentences: int
    filler_rate: float  # fillers per 100 words
    clarity: int  # 0-10
    structure: int  # 0-10
    pace_wpm: Optional[int] = None  # words per minute, voice answers only


# ----------------------------- Tracker agent output -----------------------------


@dataclass
class StudentModel:
    topic_scores: dict[str, list[int]] = field(default_factory=dict)
    misconceptions: list[str] = field(default_factory=list)
    concepts: list[str] = field(default_factory=list)
    scores: list[int] = field(default_factory=list)
    clarity: list[int] = field(default_factory=list)

    def average(self) -> float:
        return sum(self.scores) / len(self.scores) if self.scores else 0.0

    def topic_average(self, topic: str) -> Optional[float]:
        values = self.topic_scores.get(topic)
        return sum(values) / len(values) if values else None

    def weak_topics(self) -> list[str]:
        return [
            topic
            for topic, values in self.topic_scores.items()
            if sum(values) / len(values) < 5
        ]

    def strong_topics(self) -> list[str]:
        return [
            topic
            for topic, values in self.topic_scores.items()
            if sum(values) / len(values) >= 7.5
        ]

    def to_dict(self) -> dict[str, Any]:
        return {
            "topic_scores": self.topic_scores,
            "misconceptions": self.misconceptions,
            "concepts": self.concepts,
            "scores": self.scores,
            "clarity": self.clarity,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "StudentModel":
        return cls(
            topic_scores={k: list(v) for k, v in data.get("topic_scores", {}).items()},
            misconceptions=list(data.get("misconceptions", [])),
            concepts=list(data.get("concepts", [])),
            scores=list(data.get("scores", [])),
            clarity=list(data.get("clarity", [])),
        )


# ----------------------------- Controller / question outputs -----------------------------


@dataclass
class Decision:
    action: str  # next | follow_up | probe | deepen | finish
    topic: str
    difficulty: str
    reason: str
    note: str = ""  # e.g. the misconception to probe


@dataclass
class NextQuestion:
    text: str
    topic: str
    difficulty: str
    kind: str = "main"  # main | follow_up | probe | deepen
    source: str = "rules"


# ----------------------------- Proctor / report outputs -----------------------------


@dataclass
class ProctorReport:
    risk: str  # low | medium | high
    flags: list[str]
    counts: dict[str, int]


@dataclass
class FinalReport:
    summary: str
    strengths: list[str]
    improvements: list[str]
    recommendation: str
    source: str = "rules"
