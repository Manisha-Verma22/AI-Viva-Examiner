"""Runs the Supervisor's graphs with LangGraph instead of the built-in runner.

Enable with VIVA_ENGINE=langgraph in backend/.env and `pip install langgraph`.
The agents and the graph definitions do not change; this file only translates
the same nodes and edges into a LangGraph StateGraph.
"""

from typing import Any, TypedDict

_KEYS = (
    "ctx", "knowledge", "plan", "model", "control", "decision", "topic",
    "question", "answer", "answered", "evaluation", "communication",
    "next_question", "events", "turns", "overall", "proctor", "report",
    "speech_seconds", "traces",
)

_compiled: dict[int, Any] = {}


def run_with_langgraph(graph: Any, state: dict) -> dict:
    from langgraph.graph import END, START, StateGraph  # ImportError -> caller falls back

    key = id(graph)

    if key not in _compiled:
        state_type = TypedDict("VivaState", {name: Any for name in _KEYS}, total=False)
        builder = StateGraph(state_type)

        for name, node in graph.nodes.items():
            builder.add_node(name, node)

        builder.add_edge(START, graph.entry)

        for name, edge in graph.edges.items():
            if callable(edge):
                builder.add_conditional_edges(name, edge)
            else:
                builder.add_edge(name, END if edge == "__end__" else edge)

        _compiled[key] = builder.compile()

    return _compiled[key].invoke(state)
