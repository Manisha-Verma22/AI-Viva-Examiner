"""AGENT 7 - Adaptive controller.

Input : VivaPlan, StudentModel (from the Tracker), the latest Evaluation,
        and what has already happened in this viva (control state)
Output: Decision - next | follow_up | probe | deepen | finish

Rules only (fast and predictable). The Question agent depends on it.
"""

from .contracts import Decision, Evaluation, StudentModel, VivaPlan


def new_control() -> dict:
    return {"last_action": "start", "followups": {}, "deepened": {}, "probed": []}


class AdaptiveController:
    name = "controller"

    def run(
        self,
        plan: VivaPlan,
        model: StudentModel,
        control: dict,
        evaluation: Evaluation,
        topic: str,
        answered: int,
        limit: int,
    ) -> Decision:
        if answered >= limit:
            return Decision("finish", topic, "medium", "Question limit reached.")

        remaining = limit - answered
        followups = control["followups"].get(topic, 0)

        # 1. A wrong belief was found -> ask the student to justify or fix it
        fresh = [m for m in evaluation.misconceptions if m not in control["probed"]]

        if fresh and followups < 1:
            control["probed"].append(fresh[0])
            control["followups"][topic] = followups + 1
            control["last_action"] = "probe"

            return Decision(
                "probe", topic, "medium",
                "A misconception was detected in the last answer.",
                note=fresh[0],
            )

        # 2. The student struggled -> simplify once on this topic
        if evaluation.score <= 4 and followups < 1:
            control["followups"][topic] = followups + 1
            control["last_action"] = "follow_up"

            return Decision(
                "follow_up", topic, "easy",
                f"Score {evaluation.score}/10 - checking the basics.",
            )

        # 3. A strong answer -> go deeper once per topic (if there is room)
        if evaluation.score >= 9 and not control["deepened"].get(topic) and remaining > 1:
            control["deepened"][topic] = True
            control["last_action"] = "deepen"

            return Decision(
                "deepen", topic, "hard",
                f"Score {evaluation.score}/10 - stretching the student.",
            )

        # 4. Otherwise follow the plan; revisit weak topics when there is room
        slot = plan.next_slot()
        topic_to_ask = slot.topic
        difficulty = slot.difficulty
        weak = [t for t in model.weak_topics() if t != topic]

        if weak and remaining > 1 and control["last_action"] != "revisit":
            topic_to_ask, difficulty = weak[0], "easy"
            control["last_action"] = "revisit"
            reason = f"Revisiting a weak topic: {topic_to_ask}."
        else:
            control["last_action"] = "next"
            reason = "Moving on to the next planned topic."

        return Decision("next", topic_to_ask, difficulty, reason)
