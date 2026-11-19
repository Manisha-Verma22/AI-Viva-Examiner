"""AGENT 2 - Planner agent.

Input : viva context + KnowledgeBase (topics)
Output: VivaPlan = an ordered list of slots (topic, difficulty, focus)

Runs once, before the first question. The Question agent and the Adaptive
controller both depend on this plan.
"""

import logging

from .contracts import DIFFICULTIES, KnowledgeBase, PlanSlot, VivaContext, VivaPlan
from .llm import chat_json, llm_enabled

log = logging.getLogger("elysian.agents")


def _ramp(count: int) -> list[str]:
    if count <= 1:
        return ["medium"]

    levels = []

    for index in range(count):
        position = index / (count - 1)
        levels.append("easy" if position < 0.35 else "medium" if position < 0.75 else "hard")

    return levels


class PlannerAgent:
    name = "planner"

    def run(self, ctx: VivaContext, knowledge: KnowledgeBase) -> VivaPlan:
        count = max(1, ctx.question_limit)

        if llm_enabled():
            try:
                return self._with_llm(ctx, knowledge, count)
            except Exception as error:  # noqa: BLE001
                log.warning("Planner AI failed, using rules: %s", error)

        return self._with_rules(knowledge, count)

    def _with_rules(self, knowledge: KnowledgeBase, count: int) -> VivaPlan:
        topics = knowledge.topics or ["Core concepts"]
        levels = _ramp(count)

        slots = [
            PlanSlot(topic=topics[index % len(topics)], difficulty=levels[index])
            for index in range(count)
        ]

        return VivaPlan(slots=slots, source="rules")

    def _with_llm(self, ctx: VivaContext, knowledge: KnowledgeBase, count: int) -> VivaPlan:
        system = (
            "You plan a university viva (oral exam). Choose topics ONLY from the "
            "given list, spread them sensibly, and start easy then get harder. "
            f"Return exactly {count} slots. "
            'Reply with JSON only: {"slots": [{"topic": "...", '
            '"difficulty": "easy|medium|hard", "focus": "short phrase"}]}'
        )
        user = (
            f"Subject: {ctx.subject}\nCourse: {ctx.course}, {ctx.semester}\n"
            f"Allowed topics: {knowledge.topics}\n"
            f"Duration: {ctx.duration_minutes} minutes"
        )

        data = chat_json(system, user, max_tokens=500)
        allowed = set(knowledge.topics)
        slots: list[PlanSlot] = []

        for raw in data.get("slots", [])[:count]:
            topic = str(raw.get("topic", "")).strip()
            difficulty = str(raw.get("difficulty", "medium")).lower()

            slots.append(
                PlanSlot(
                    topic=topic if topic in allowed else knowledge.topics[0],
                    difficulty=difficulty if difficulty in DIFFICULTIES else "medium",
                    focus=str(raw.get("focus", ""))[:80],
                )
            )

        if not slots:
            raise ValueError("empty plan")

        while len(slots) < count:
            slots.append(slots[-1])

        return VivaPlan(slots=slots, source="ai")
