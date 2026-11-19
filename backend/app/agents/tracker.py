"""AGENT 6 - Tracker agent (concepts and misconceptions).

Input : previous StudentModel + this turn's topic, Evaluation and
        CommunicationReport
Output: updated StudentModel (scores per topic, concepts shown,
        misconceptions found, clarity history)

Depends on the Evaluator and the Communication agent. The Adaptive
controller and the Report agent depend on the model it builds.
"""

from .contracts import CommunicationReport, Evaluation, StudentModel


class TrackerAgent:
    name = "tracker"

    def run(
        self,
        model: StudentModel,
        topic: str,
        evaluation: Evaluation,
        communication: CommunicationReport,
    ) -> StudentModel:
        model.scores.append(evaluation.score)
        model.clarity.append(communication.clarity)
        model.topic_scores.setdefault(topic, []).append(evaluation.score)

        for concept in evaluation.concepts:
            if concept not in model.concepts:
                model.concepts.append(concept)

        for misconception in evaluation.misconceptions:
            if misconception not in model.misconceptions:
                model.misconceptions.append(misconception)

        return model
