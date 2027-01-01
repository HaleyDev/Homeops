"""Test doubles for business code that depends on ClaudeCodeExecutor."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..types import ReviewExecutionResult


@dataclass(frozen=True, slots=True)
class FakeExecutionCall:
    run_id: str
    workspace: Path
    skill_name: str | None
    skill_names: tuple[str, ...] = ()


class FakeClaudeCodeExecutor:
    """Return configured results without starting the SDK or a model request."""

    def __init__(self, *outcomes: ReviewExecutionResult | Exception):
        if not outcomes:
            raise ValueError('At least one fake outcome must be configured.')
        self._outcomes = list(outcomes)
        self.calls: list[FakeExecutionCall] = []

    async def execute(
        self,
        *,
        run_id: Any,
        workspace: str | Path,
        skill_name: str | None = None,
        skill_names: list[str] | None = None,
    ) -> ReviewExecutionResult:
        self.calls.append(
            FakeExecutionCall(
                run_id=str(run_id),
                workspace=Path(workspace),
                skill_name=skill_name,
                skill_names=tuple(skill_names or ()),
            )
        )
        if len(self._outcomes) > 1:
            outcome = self._outcomes.pop(0)
        else:
            outcome = self._outcomes[0]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome
