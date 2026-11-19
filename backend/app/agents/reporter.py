"""AGENT 9 - Report agent.

Input : StudentModel (Tracker), VivaPlan, answered turns, ProctorReport
Output: FinalReport (summary, strengths, improvements, recommendation)

Runs once at the end. It depends on almost every other agent.
"""

import logging

from .contracts import FinalReport, ProctorReport, StudentModel, VivaContext
from .llm import chat_json, llm_enabled

log = logging.getLogger("elysian.agents")


class ReportAgent:
    name = "report"

    def run(
        self,
        ctx: VivaContext,
        model: StudentModel,
        proctor: ProctorReport,
        overall: int,
    ) -> FinalReport:
        if llm_enabled():
            try:
                return self._with_llm(ctx, model, proctor, overall)
            except Exception as error:  # noqa: BLE001
                log.warning("Report AI failed, using rules: %s", error)

        return self._with_rules(ctx, model, proctor, overall)

    def _with_rules(
        self, ctx: VivaContext, model: StudentModel, proctor: ProctorReport, overall: int
    ) -> FinalReport:
        strong = model.strong_topics()
        weak = model.weak_topics()

        level = "strong" if overall >= 80 else "satisfactory" if overall >= 60 else "weak"
        summary = (
            f"The student scored {overall}% in {ctx.subject}, a {level} performance "
            f"across {len(model.scores)} question(s)."
        )

        strengths = [f"Good command of {topic}." for topic in strong]
        strengths += [f"Showed understanding of {c}." for c in model.concepts[:2]]

        improvements = [f"Revise {topic}." for topic in weak]
        improvements += [f"Misconception: {m}" for m in model.misconceptions[:2]]

        if model.clarity and sum(model.clarity) / len(model.clarity) < 5:
            improvements.append("Work on explaining answers clearly and in more detail.")

        if overall >= 80:
            recommendation = "Ready to progress."
        elif overall >= 60:
            recommendation = "Review the weaker topics before the next assessment."
        else:
            recommendation = "Recommend revision and a follow-up viva."

        if proctor.risk != "low":
            recommendation += " Check the integrity flags before finalising marks."

        return FinalReport(
            summary=summary,
            strengths=strengths or ["No standout strengths recorded."],
            improvements=improvements or ["No major gaps found."],
            recommendation=recommendation,
            source="rules",
        )

    def _with_llm(
        self, ctx: VivaContext, model: StudentModel, proctor: ProctorReport, overall: int
    ) -> FinalReport:
        system = (
            "You write a short, fair assessment report on a student's viva for "
            "their teacher. Use only the facts given. Be specific and concise. "
            'Reply with JSON only: {"summary": "2 sentences", "strengths": '
            '["..."], "improvements": ["..."], "recommendation": "1 sentence"}'
        )
        user = (
            f"Subject: {ctx.subject} ({ctx.course}, {ctx.semester})\n"
            f"Overall score: {overall}%\n"
            f"Scores per question: {model.scores}\n"
            f"Scores per topic: {model.topic_scores}\n"
            f"Concepts shown: {model.concepts}\n"
            f"Misconceptions: {model.misconceptions}\n"
            f"Clarity scores: {model.clarity}\n"
            f"Integrity: risk {proctor.risk}, flags {proctor.flags}"
        )

        data = chat_json(system, user, max_tokens=500)

        return FinalReport(
            summary=str(data.get("summary", "")).strip()[:600],
            strengths=[str(s)[:200] for s in data.get("strengths", [])][:5],
            improvements=[str(s)[:200] for s in data.get("improvements", [])][:5],
            recommendation=str(data.get("recommendation", "")).strip()[:300],
            source="ai",
        )
