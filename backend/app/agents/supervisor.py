"""SUPERVISOR - the orchestrator that makes the agents work together.

Every agent is a separate class that does one job. The Supervisor wires them
into three small graphs. An arrow means "the next agent needs the previous
agent's output":

  START of a viva:
      knowledge --> planner --> question

  EACH ANSWER:
      knowledge --> evaluator --> communication --> tracker --> controller
                                                                   |
                                          (finish) <--+--> question (next | follow_up | probe | deepen)

  END of a viva:
      proctor --> report

Each graph is plain data (nodes + edges), so it can run with the built-in
runner below or with LangGraph (set VIVA_ENGINE=langgraph) with no change to
the agents.
"""

import logging
import time
from dataclasses import dataclass
from typing import Any, Callable, Union

from ..config import settings
from .communication import CommunicationAgent
from .contracts import (
    Decision,
    StudentModel,
    VivaContext,
    VivaPlan,
)
from .controller import AdaptiveController, new_control
from .evaluator import EvaluatorAgent
from .knowledge import KnowledgeAgent
from .planner import PlannerAgent
from .proctor import ProctorAgent
from .question import QuestionAgent
from .reporter import ReportAgent
from .tracker import TrackerAgent

log = logging.getLogger("elysian.agents")

END = "__end__"  # same value LangGraph uses for its END

Node = Callable[[dict], dict]
Edge = Union[str, Callable[[dict], str]]


@dataclass
class Graph:
    entry: str
    nodes: dict[str, Node]
    edges: dict[str, Edge]


def run_native(graph: Graph, state: dict) -> dict:
    """The built-in graph runner: follow the edges until END."""
    state = dict(state)
    current = graph.entry

    for _ in range(20):  # safety limit
        if current == END:
            return state

        state.update(graph.nodes[current](state))
        edge = graph.edges[current]
        current = edge(state) if callable(edge) else edge

    raise RuntimeError("Agent graph did not finish.")


class Supervisor:
    def __init__(self) -> None:
        self.knowledge_agent = KnowledgeAgent()
        self.planner_agent = PlannerAgent()
        self.question_agent = QuestionAgent()
        self.evaluator_agent = EvaluatorAgent()
        self.communication_agent = CommunicationAgent()
        self.tracker_agent = TrackerAgent()
        self.controller_agent = AdaptiveController()
        self.proctor_agent = ProctorAgent()
        self.report_agent = ReportAgent()

        self.start_graph = self._build_start_graph()
        self.answer_graph = self._build_answer_graph()
        self.finish_graph = self._build_finish_graph()

    # ------------------------- tracing -------------------------

    @staticmethod
    def _traced(name: str, fn: Node) -> Node:
        """Wrap an agent step: time it and add a line to state['traces']."""

        def run(state: dict) -> dict:
            started = time.perf_counter()
            update = fn(state)
            info = update.pop("_trace", {})
            milliseconds = int((time.perf_counter() - started) * 1000)

            entry = {
                "agent": name,
                "source": info.get("source", "rules"),
                "ms": milliseconds,
                "note": info.get("note", "")[:200],
            }
            update["traces"] = list(state.get("traces", [])) + [entry]
            return update

        return run

    # ------------------------- graph: start -------------------------

    def _build_start_graph(self) -> Graph:
        def knowledge(state: dict) -> dict:
            kb = self.knowledge_agent.run(state["ctx"])
            return {
                "knowledge": kb,
                "_trace": {
                    "source": kb.source,
                    "note": f"{len(kb.topics)} topics, {len(kb.passages)} passages",
                },
            }

        def plan(state: dict) -> dict:
            plan_ = self.planner_agent.run(state["ctx"], state["knowledge"])
            slot = plan_.next_slot()
            return {
                "plan": plan_,
                "model": StudentModel(),
                "control": new_control(),
                "decision": Decision("next", slot.topic, slot.difficulty, "First planned topic."),
                "_trace": {
                    "source": plan_.source,
                    "note": ", ".join(f"{s.topic} ({s.difficulty})" for s in plan_.slots),
                },
            }

        def question(state: dict) -> dict:
            q = self.question_agent.run(
                state["ctx"], state["decision"], state["knowledge"], state["model"]
            )
            return {
                "next_question": q,
                "_trace": {"source": q.source, "note": f"{q.kind}: {q.topic} ({q.difficulty})"},
            }

        return Graph(
            entry="knowledge",
            nodes={
                "knowledge": self._traced("knowledge", knowledge),
                "planner": self._traced("planner", plan),
                "question": self._traced("question", question),
            },
            edges={"knowledge": "planner", "planner": "question", "question": END},
        )

    # ------------------------- graph: answer -------------------------

    def _build_answer_graph(self) -> Graph:
        def knowledge(state: dict) -> dict:
            kb = self.knowledge_agent.run(state["ctx"])
            return {
                "knowledge": kb,
                "_trace": {"source": kb.source, "note": f"{len(kb.passages)} passages"},
            }

        def evaluate(state: dict) -> dict:
            evaluation = self.evaluator_agent.run(
                state["ctx"], state["knowledge"], state["question"], state["answer"]
            )
            return {
                "evaluation": evaluation,
                "_trace": {
                    "source": evaluation.source,
                    "note": f"score {evaluation.score}/10, {len(evaluation.misconceptions)} misconception(s)",
                },
            }

        def communicate(state: dict) -> dict:
            report = self.communication_agent.run(
                state["answer"], state.get("speech_seconds")
            )
            pace = f", {report.pace_wpm} wpm" if report.pace_wpm else ""
            return {
                "communication": report,
                "_trace": {
                    "source": "rules",
                    "note": f"clarity {report.clarity}/10{pace}",
                },
            }

        def track(state: dict) -> dict:
            model = self.tracker_agent.run(
                state["model"], state["topic"], state["evaluation"], state["communication"]
            )
            return {
                "model": model,
                "_trace": {
                    "source": "rules",
                    "note": f"avg {model.average():.1f}, weak: {model.weak_topics() or '-'}",
                },
            }

        def decide(state: dict) -> dict:
            decision = self.controller_agent.run(
                state["plan"], state["model"], state["control"], state["evaluation"],
                state["topic"], state["answered"], state["ctx"].question_limit,
            )
            return {
                "decision": decision,
                "_trace": {"source": "rules", "note": f"{decision.action}: {decision.reason}"},
            }

        def question(state: dict) -> dict:
            q = self.question_agent.run(
                state["ctx"], state["decision"], state["knowledge"], state["model"]
            )
            return {
                "next_question": q,
                "_trace": {"source": q.source, "note": f"{q.kind}: {q.topic} ({q.difficulty})"},
            }

        def after_decision(state: dict) -> str:
            return END if state["decision"].action == "finish" else "question"

        return Graph(
            entry="knowledge",
            nodes={
                "knowledge": self._traced("knowledge", knowledge),
                "evaluator": self._traced("evaluator", evaluate),
                "communication": self._traced("communication", communicate),
                "tracker": self._traced("tracker", track),
                "controller": self._traced("controller", decide),
                "question": self._traced("question", question),
            },
            edges={
                "knowledge": "evaluator",
                "evaluator": "communication",
                "communication": "tracker",
                "tracker": "controller",
                "controller": after_decision,
                "question": END,
            },
        )

    # ------------------------- graph: finish -------------------------

    def _build_finish_graph(self) -> Graph:
        def proctor(state: dict) -> dict:
            report = self.proctor_agent.run(state["events"], state["turns"])
            return {
                "proctor": report,
                "_trace": {"source": "rules", "note": f"risk {report.risk}, {len(report.flags)} flag(s)"},
            }

        def report(state: dict) -> dict:
            final = self.report_agent.run(
                state["ctx"], state["model"], state["proctor"], state["overall"]
            )
            return {"report": final, "_trace": {"source": final.source, "note": "final report"}}

        return Graph(
            entry="proctor",
            nodes={
                "proctor": self._traced("proctor", proctor),
                "report": self._traced("report", report),
            },
            edges={"proctor": "report", "report": END},
        )

    # ------------------------- running -------------------------

    def _run(self, graph: Graph, state: dict) -> dict:
        if settings.viva_engine == "langgraph":
            try:
                from .langgraph_adapter import run_with_langgraph

                return run_with_langgraph(graph, state)
            except ImportError:
                log.warning("langgraph is not installed; using the built-in runner.")

        return run_native(graph, state)

    # ------------------------- public API -------------------------

    def start(self, ctx: VivaContext) -> dict:
        """Plan the viva and produce the first question."""
        return self._run(self.start_graph, {"ctx": ctx, "traces": []})

    def answer(
        self,
        ctx: VivaContext,
        plan: VivaPlan,
        model: StudentModel,
        control: dict,
        question: str,
        topic: str,
        answer: str,
        answered: int,
        speech_seconds: float | None = None,
    ) -> dict:
        """Evaluate one answer and decide what happens next."""
        return self._run(
            self.answer_graph,
            {
                "ctx": ctx, "plan": plan, "model": model, "control": control,
                "question": question, "topic": topic, "answer": answer,
                "answered": answered, "speech_seconds": speech_seconds,
                "traces": [],
            },
        )

    def finish(
        self,
        ctx: VivaContext,
        model: StudentModel,
        events: list[dict[str, Any]],
        turns: list[dict[str, Any]],
        overall: int,
    ) -> dict:
        """Review integrity and write the final report."""
        return self._run(
            self.finish_graph,
            {
                "ctx": ctx, "model": model, "events": events,
                "turns": turns, "overall": overall, "traces": [],
            },
        )
