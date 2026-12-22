"""Stable, safe exceptions raised by the Claude Code adapter."""


class ClaudeCodeError(Exception):
    """Base exception with a stable machine-readable error code."""

    code = 'EXECUTION_ERROR'
    default_message = 'Claude Code execution failed.'

    def __init__(self, message: str | None = None, *, code: str | None = None):
        super().__init__(message or self.default_message)
        if code is not None:
            self.code = code


class ConfigurationError(ClaudeCodeError):
    code = 'CONFIGURATION_ERROR'
    default_message = 'Claude Code executor configuration is invalid.'


class WorkspaceError(ClaudeCodeError):
    code = 'WORKSPACE_ERROR'
    default_message = 'The Claude Code workspace is invalid.'


class SkillDefinitionError(ClaudeCodeError):
    code = 'SKILL_ERROR'
    default_message = 'The requested Claude Code Skill is invalid or unavailable.'


class OutputSchemaError(ClaudeCodeError):
    code = 'OUTPUT_SCHEMA_ERROR'
    default_message = 'Claude Code returned output that does not match the Skill schema.'


class ClaudeCodeExecutionError(ClaudeCodeError):
    pass


class ClaudeCodeTimeoutError(ClaudeCodeError):
    code = 'MODEL_TIMEOUT'
    default_message = 'Claude Code execution exceeded the configured timeout.'
