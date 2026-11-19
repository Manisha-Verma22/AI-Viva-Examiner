"""AGENT 5 - Communication agent.

Input : the student's answer text
Output: CommunicationReport (clarity, structure, filler rate)

Pure rules, no AI, so it adds no delay. The Tracker depends on it. When
voice answers exist, this is where speaking pace and pauses will be added.
"""

import re

from .contracts import CommunicationReport, clamp

FILLERS = re.compile(r"\b(um+|uh+|er+|like|you know|basically|actually|kind of|sort of)\b", re.I)
LINKERS = re.compile(r"\b(first|second|finally|because|therefore|however|for example|in summary|so)\b", re.I)


class CommunicationAgent:
    name = "communication"

    def run(
        self, answer: str, speech_seconds: float | None = None
    ) -> CommunicationReport:
        words = re.findall(r"\w+", answer)
        count = len(words)
        sentences = len([s for s in re.split(r"[.!?]+", answer) if s.strip()]) or 1

        # Speech recognition often returns text with no punctuation
        if sentences == 1 and count > 25:
            sentences = max(1, round(count / 18))

        pace = None

        if speech_seconds and speech_seconds >= 3 and count >= 5:
            pace = round(count / speech_seconds * 60)
        fillers = len(FILLERS.findall(answer))
        filler_rate = fillers / count * 100 if count else 0.0
        average_sentence = count / sentences

        clarity = 7.0
        clarity -= min(filler_rate / 3, 3)
        clarity -= 2 if count < 8 else 0
        clarity -= 1.5 if average_sentence > 40 else 0
        clarity += 1 if 12 <= average_sentence <= 28 else 0

        if pace is not None:
            if pace < 70 or pace > 200:
                clarity -= 1.5  # too slow / too rushed
            elif 110 <= pace <= 170:
                clarity += 1  # comfortable speaking pace

        structure = 3 + min(len(LINKERS.findall(answer)), 4) + (2 if sentences >= 2 else 0)

        return CommunicationReport(
            words=count,
            sentences=sentences,
            filler_rate=round(filler_rate, 1),
            clarity=clamp(clarity),
            structure=clamp(structure),
            pace_wpm=pace,
        )
