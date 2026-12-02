from collections.abc import Callable
from dataclasses import dataclass


@dataclass
class Tools:
    """Read-only evidence sources. Swapped for fixtures in the evaluation suite."""

    metrics: Callable[[str], dict]
    logs: Callable[[str], list[str]]
    deployments: Callable[[str], list[dict]]
