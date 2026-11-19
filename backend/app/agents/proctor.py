"""AGENT 8 - Proctor agent.

Input : the saved proctoring events + the timing of each answer
Output: ProctorReport (risk level and flags)

Rules for now. Camera or audio signals can be added later without
changing the other agents.
"""

import re
from collections import Counter

from .contracts import ProctorReport


class ProctorAgent:
    name = "proctor"

    def run(self, events: list[dict], turns: list[dict]) -> ProctorReport:
        counts = Counter(event["type"] for event in events)
        flags: list[str] = []
        risk = "low"

        if counts["screen_share_stopped"]:
            flags.append("Screen sharing was stopped during the viva.")
            risk = "high"

        hidden = counts["tab_hidden"]

        if hidden:
            flags.append(f"Left the exam tab {hidden} time(s).")
            risk = "high" if hidden >= 3 else max(risk, "medium", key=_rank)

        blurred = counts["window_blur"]

        if blurred >= 3:
            flags.append(f"Window lost focus {blurred} time(s).")
            risk = max(risk, "medium", key=_rank)

        # Long answers submitted very quickly can mean copy-pasting
        for turn in turns:
            seconds = turn.get("seconds")
            words = len(re.findall(r"\w+", turn.get("answer", "")))

            if seconds is not None and words >= 40 and seconds < 8:
                flags.append(
                    f"Question {turn['position']}: a {words}-word answer was submitted in {seconds}s."
                )
                risk = max(risk, "medium", key=_rank)

        return ProctorReport(risk=risk, flags=flags, counts=dict(counts))


def _rank(level: str) -> int:
    return {"low": 0, "medium": 1, "high": 2}[level]
