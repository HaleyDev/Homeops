"""Read-only tool policy for one prepared Claude Code workspace."""

from pathlib import Path, PureWindowsPath
from typing import Any

import structlog
from claude_agent_sdk import (
    PermissionResultAllow,
    PermissionResultDeny,
    ToolPermissionContext,
)


logger = structlog.get_logger(__name__)

READ_ONLY_TOOLS = ('Skill', 'Read', 'Grep', 'Glob')
DISALLOWED_TOOLS = (
    'Bash',
    'Edit',
    'Write',
    'NotebookEdit',
    'WebFetch',
    'WebSearch',
    'Task',
    'TodoWrite',
)


class ReadOnlyPermissionPolicy:
    """Allow workspace reads and, when configured, only the selected Skill."""

    def __init__(
        self,
        *,
        run_id: str,
        workspace: Path,
        skill_name: str | None = None,
        skill_names: tuple[str, ...] | list[str] | None = None,
    ):
        self.run_id = run_id
        self.workspace = workspace.resolve(strict=True)
        self.skill_name = skill_name
        if skill_names is not None:
            self.allowed_skills = frozenset(skill_names)
        elif skill_name is not None:
            self.allowed_skills = frozenset({skill_name})
        else:
            self.allowed_skills = frozenset()

    async def can_use_tool(
        self,
        tool_name: str,
        input_data: dict[str, Any],
        context: ToolPermissionContext,
    ) -> PermissionResultAllow | PermissionResultDeny:
        del context
        if tool_name not in READ_ONLY_TOOLS:
            return self._deny(tool_name, 'Tool is not available in read-only review mode.')

        try:
            if tool_name == 'Skill':
                self._validate_skill(input_data)
            elif tool_name == 'Read':
                self._resolve_path(input_data.get('file_path'))
            elif tool_name == 'Grep':
                self._resolve_optional_path(input_data.get('path'))
                self._validate_optional_pattern(input_data.get('glob'))
            elif tool_name == 'Glob':
                self._resolve_optional_path(input_data.get('path'))
                self._validate_pattern(input_data.get('pattern'))
        except ValueError as exc:
            return self._deny(tool_name, str(exc))

        return PermissionResultAllow(updated_input=input_data)

    def _validate_skill(self, input_data: dict[str, Any]) -> None:
        requested_skill = input_data.get('skill')
        if (
            not isinstance(requested_skill, str)
            or requested_skill not in self.allowed_skills
        ):
            raise ValueError('Only the Skills assigned to this run may be executed.')

    def _resolve_optional_path(self, raw_path: Any) -> None:
        if raw_path is not None:
            self._resolve_path(raw_path)

    def _resolve_path(self, raw_path: Any) -> Path:
        if not isinstance(raw_path, str) or not raw_path.strip():
            raise ValueError('A non-empty relative file path is required.')
        if '\x00' in raw_path:
            raise ValueError('File paths containing null bytes are not allowed.')

        candidate = Path(raw_path)
        if candidate.is_absolute() or PureWindowsPath(raw_path).is_absolute():
            raise ValueError('Absolute file paths are not allowed.')
        if '..' in candidate.parts:
            raise ValueError('Path traversal outside the workspace is not allowed.')

        try:
            resolved = (self.workspace / candidate).resolve(strict=False)
        except (OSError, RuntimeError) as exc:
            raise ValueError('The requested file path cannot be resolved safely.') from exc
        if not resolved.is_relative_to(self.workspace):
            raise ValueError('The requested file path leaves the assigned workspace.')
        return resolved

    def _validate_optional_pattern(self, pattern: Any) -> None:
        if pattern is not None:
            self._validate_pattern(pattern)

    def _validate_pattern(self, pattern: Any) -> None:
        if not isinstance(pattern, str) or not pattern.strip():
            raise ValueError('A non-empty relative search pattern is required.')
        if '\x00' in pattern:
            raise ValueError('Search patterns containing null bytes are not allowed.')
        if Path(pattern).is_absolute() or PureWindowsPath(pattern).is_absolute():
            raise ValueError('Absolute search patterns are not allowed.')
        if '..' in Path(pattern).parts:
            raise ValueError('Search patterns containing parent traversal are not allowed.')

    def _deny(self, tool_name: str, reason: str) -> PermissionResultDeny:
        logger.warning(
            'claude_code_permission_denied',
            run_id=self.run_id,
            skill_names=sorted(self.allowed_skills),
            tool_name=tool_name,
            reason=reason,
        )
        return PermissionResultDeny(message=reason, interrupt=True)
