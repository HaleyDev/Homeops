import asyncio
import logging
from pathlib import Path
import shutil

from celery import shared_task
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from system_setting.models import SelectionCategory
from system_setting.services import (
    ModelConfigurationError,
    get_effective_model_config,
)
from utils.claude_code import ClaudeCodeError, ClaudeCodeExecutor
from utils.gitlab import GitLabClient, GitLabError

from .models import CodeReviewRun, CodeReviewWorkspace

logger = logging.getLogger(__name__)

DISPATCH_ERROR = 'Code review task dispatch failed.'


@shared_task(name='ai_review.code_review.execute')
def execute_code_review(run_id: int) -> None:
    """检出指定提交，并执行配置好的评审 Skill。"""
    run = _claim_run(run_id)
    if run is None:
        logger.info('Code review run was already claimed: run_id=%s', run_id)
        return

    try:
        workspace = _create_workspace(run)
        skill_name = _copy_review_skill(workspace)
        with _build_gitlab_client() as gitlab_client:
            gitlab_client.checkout_repository(
                project_id=run.project_id,
                target_dir=str(workspace / 'repo'),
                commit_sha=run.sha,
            )

        executor = _build_claude_executor()
        result = asyncio.run(
            executor.execute(
                run_id=run.id,
                workspace=workspace,
                skill_name=skill_name,
            )
        )
        output = _validate_structured_output(result.structured_output)
        _mark_succeeded(run.id, output)
    except Exception as exc:
        error_message = _execution_error_message(exc)
        _mark_failed(run.id, error_message)
        logger.error(
            'Code review execution failed: run_id=%s error_type=%s',
            run.id,
            type(exc).__name__,
        )
        return

    logger.info('Code review execution succeeded: run_id=%s', run.id)


def _claim_run(run_id: int) -> CodeReviewRun | None:
    """原子认领待执行任务，避免重复投递导致重复执行。"""
    with transaction.atomic():
        run = (
            CodeReviewRun.objects.select_for_update()
            .filter(pk=run_id, status=CodeReviewRun.Status.PENDING)
            .first()
        )
        if run is None:
            return None

        now = timezone.now()
        run.status = CodeReviewRun.Status.RUNNING
        run.error_message = ''
        run.started_at = now
        run.updated_at = now
        run.save(
            update_fields=['status', 'error_message', 'started_at', 'updated_at']
        )
        return run


def _create_workspace(run: CodeReviewRun) -> Path:
    """创建并登记独立工作区，数据库写入失败时补偿删除目录。"""
    root = Path(settings.AI_REVIEW_WORKSPACE_ROOT).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    workspace = root / str(run.id)
    workspace.mkdir()

    try:
        CodeReviewWorkspace.objects.create(run=run, path=str(workspace))
    except Exception:
        try:
            shutil.rmtree(workspace)
        except OSError:
            logger.warning(
                'Workspace compensation failed: run_id=%s',
                run.id,
            )
        raise
    return workspace


def _copy_review_skill(workspace: Path) -> str:
    """将内置的受信任 Skill 复制到任务独立工作区。"""
    skill_name = []
    source = Path(settings.AI_REVIEW_SKILL_ROOT) / skill_name
    target = workspace / '.claude' / 'skills' / skill_name
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, target)
    return skill_name


def _build_gitlab_client() -> GitLabClient:
    return GitLabClient(
        base_url=settings.AI_REVIEW_GITLAB_BASE_URL,
        token=settings.AI_REVIEW_GITLAB_BOT_TOKEN,
    )


def _build_claude_executor() -> ClaudeCodeExecutor:
    """按当前代码模型选择创建本次评审使用的执行器。"""
    config = get_effective_model_config(SelectionCategory.CODE)
    env = {
        'ANTHROPIC_API_KEY': config.api_key,
        'ANTHROPIC_BASE_URL': config.base_url,
    }

    return ClaudeCodeExecutor(
        model=config.model_key,
        env=env,
        max_turns=settings.AI_REVIEW_CLAUDE_MAX_TURNS,
        timeout_seconds=settings.AI_REVIEW_CLAUDE_TIMEOUT_SECONDS,
    )


def _validate_structured_output(output) -> dict:
    """将通用评审 Schema 映射到当前 CodeReviewRun 字段。"""
    if not isinstance(output, dict):
        raise ValueError('Claude Code structured output must be an object.')

    summary = output.get('summary', '')
    suggestions = output.get('recommendation', output.get('suggestions', ''))
    findings = output.get('findings', [])
    if not isinstance(summary, str) or not isinstance(suggestions, str):
        raise ValueError('Review summary and recommendation must be strings.')
    if not isinstance(findings, list) or not all(
        isinstance(finding, dict) for finding in findings
    ):
        raise ValueError('Review findings must be a list of objects.')

    return {
        'summary': summary,
        'suggestions': suggestions,
        'findings': findings,
    }


def _mark_succeeded(run_id: int, output: dict) -> None:
    now = timezone.now()
    CodeReviewRun.objects.filter(
        pk=run_id,
        status=CodeReviewRun.Status.RUNNING,
    ).update(
        status=CodeReviewRun.Status.SUCCEEDED,
        summary=output['summary'],
        suggestions=output['suggestions'],
        findings=output['findings'],
        error_message='',
        finished_at=now,
        updated_at=now,
    )


def _mark_failed(run_id: int, error_message: str) -> None:
    now = timezone.now()
    CodeReviewRun.objects.filter(
        pk=run_id,
        status=CodeReviewRun.Status.RUNNING,
    ).update(
        status=CodeReviewRun.Status.FAILED,
        error_message=error_message,
        finished_at=now,
        updated_at=now,
    )


def _execution_error_message(exc: Exception) -> str:
    """返回稳定的对外错误信息，不包含凭证或内部细节。"""
    if isinstance(exc, GitLabError):
        return 'Code checkout failed.'
    if isinstance(exc, ClaudeCodeError):
        return f'Claude Code execution failed ({exc.code}).'
    if isinstance(exc, ModelConfigurationError):
        return 'Code model configuration is unavailable.'
    if isinstance(exc, OSError):
        return 'Review workspace preparation failed.'
    if isinstance(exc, ValueError):
        return 'Review configuration or result validation failed.'
    return 'Code review execution failed.'


def dispatch_code_review(run_id) -> bool:
    """投递评审任务，并保存对应的 Celery 任务 ID。"""
    try:
        result = execute_code_review.apply_async(
            kwargs={'run_id': run_id},
            queue='ai-review',
        )
    except Exception as exc:
        now = timezone.now()
        CodeReviewRun.objects.filter(
            pk=run_id,
            status=CodeReviewRun.Status.PENDING,
        ).update(
            status=CodeReviewRun.Status.FAILED,
            error_message=DISPATCH_ERROR,
            finished_at=now,
            updated_at=now,
        )
        logger.error(
            'Code review task dispatch failed: run_id=%s error=%s',
            run_id,
            type(exc).__name__,
        )
        return False

    CodeReviewRun.objects.filter(pk=run_id).update(celery_task_id=result.id)
    return True
