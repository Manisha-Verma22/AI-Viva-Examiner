"""Multi-agent viva examiner.

Separate agents, each with one job (see the module docstrings):
  knowledge, planner, question, evaluator, communication,
  tracker, controller, proctor, report
The Supervisor connects them. Use get_supervisor() from the API.
"""

from .supervisor import Supervisor

_supervisor: Supervisor | None = None


def get_supervisor() -> Supervisor:
    global _supervisor

    if _supervisor is None:
        _supervisor = Supervisor()

    return _supervisor
