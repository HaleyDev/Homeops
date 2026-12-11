"""Public types that do not expose Claude Agent SDK objects."""

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class ToolExecutionSummary:
    """Aggregated tool usage without tool arguments or output content."""

    name: str
    calls: int
    errors: int = 0


@dataclass(frozen=True, slots=True)
class ReviewExecutionResult:
    """Validated result of one read-only review Skill execution."""

    structured_output: Any
    session_id: str
    model: str
    usage: dict[str, Any] = field(default_factory=dict)
    cost_usd: float | None = None
    tool_summary: tuple[ToolExecutionSummary, ...] = ()
    duration_ms: int = 0
    num_turns: int = 0
