"""AGENT 1 - Knowledge agent (lightweight RAG).

Input : the viva context (subject, optional teacher material)
Output: KnowledgeBase = topics to cover + searchable passages

Other agents depend on it: the Planner picks topics from it, the Question
agent and the Evaluator search it for reference passages.
Retrieval here is keyword based so it needs no extra packages. Replace
`search` with embeddings + a vector store later without touching the others.
"""

import re

from .contracts import KnowledgeBase, Passage, VivaContext

SYLLABUS = {
    "data structures": [
        "Stacks and queues", "Linked lists", "Trees and BSTs",
        "Hashing", "Heaps and priority queues",
    ],
    "dbms": [
        "Normalisation", "Transactions and ACID", "Indexing",
        "Keys and constraints", "Concurrency control",
    ],
    "operating systems": [
        "Processes and threads", "CPU scheduling", "Deadlocks",
        "Memory management", "Synchronisation",
    ],
    "computer networks": [
        "TCP and UDP", "OSI and TCP/IP layers", "DNS and HTTP",
        "Routing and switching", "Reliable delivery",
    ],
    "algorithms": [
        "Complexity analysis", "Sorting", "Dynamic programming",
        "Graph traversal", "Greedy algorithms",
    ],
}

GENERIC_TOPICS = [
    "Core concepts", "Applications", "Common mistakes",
    "Trade-offs", "Real-world use",
]


def syllabus_for(subject: str) -> list[str]:
    key = subject.strip().lower()

    for name, topics in SYLLABUS.items():
        if name in key or key in name:
            return topics

    return GENERIC_TOPICS


def _chunk(text: str) -> list[Passage]:
    blocks = [block.strip() for block in re.split(r"\n\s*\n", text) if block.strip()]
    passages: list[Passage] = []
    current = ""

    for block in blocks:
        if len(current) + len(block) < 700:
            current = f"{current}\n{block}".strip()
        else:
            if current:
                passages.append(Passage(len(passages), current))
            current = block[:1500]

    if current:
        passages.append(Passage(len(passages), current))

    return passages[:40]


def _headings(text: str) -> list[str]:
    found: list[str] = []

    for line in text.splitlines():
        line = line.strip().strip("#").strip(":").strip()

        if 3 <= len(line) <= 60 and line[0].isupper() and not line.endswith("."):
            if len(line.split()) <= 7 and line not in found:
                found.append(line)

    return found[:8]


class KnowledgeAgent:
    name = "knowledge"

    def run(self, ctx: VivaContext) -> KnowledgeBase:
        syllabus = syllabus_for(ctx.subject)

        if ctx.material_text and ctx.material_text.strip():
            passages = _chunk(ctx.material_text)
            topics = _headings(ctx.material_text)

            for topic in syllabus:  # top up when the material has few headings
                if len(topics) >= 6:
                    break

                if topic not in topics:
                    topics.append(topic)

            return KnowledgeBase(ctx.subject, topics, passages, "material")

        return KnowledgeBase(ctx.subject, list(syllabus), [], "syllabus")
