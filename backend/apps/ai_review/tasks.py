import asyncio
import logging
import shutil
from pathlib import Path, PurePosixPath, PureWindowsPath

from celery import shared_task
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.skill_hub.services import SkillExportError, export_skill_files
from apps.system_setting.models import LLMProvider, SelectionCategory
from apps.system_setting.services import (
    ModelConfigurationError,
    get_effective_model_config,
)
from utils.claude_code import ClaudeCodeError, ClaudeCodeExecutor
from utils.gitlab import GitLabClient, GitLabError

from .models import CodeReviewRun, CodeReviewConfigEntry, CodeReviewWorkspace
from .services import MAX_REVIEW_SKILLS


logger = logging.getLogger(__name__)

DISPATCH_ERROR = 'Code review task dispatch failed.'


@shared_task(name='ai_review.code_review.execute')
def execute_code_review(run_id: int) -> None:
    """检出指定提交，生成 MR diff，并执行只读代码评审。"""
    run = _claim_run(run_id)
    if run is None:
        logger.info('Code review run was already claimed: run_id=%s', run_id)
        return

    workspace = None
    try:
        workspace = _create_workspace(run)
        repository = workspace / 'repo'
        with _build_gitlab_client() as gitlab_client:
            base_sha = _resolve_review_base_sha(gitlab_client, run)
            gitlab_client.checkout_repository(
                project_id=run.project_id,
                target_dir=str(repository),
                commit_sha=run.sha,
            )
            review_diff = gitlab_client.get_repository_diff(
                repository_dir=str(repository),
                base_sha=base_sha,
                head_sha=run.sha,
            )

        (workspace / 'review_diff.patch').write_text(review_diff, encoding='utf-8')
        if not review_diff.strip():
            _mark_succeeded(
                run.id,
                {
                    'summary': 'No changes to review.',
                    'suggestions': 'No changes are required.',
                    'findings': [],
                },
            )
            logger.info('Code review execution succeeded: run_id=%s', run.id)
            return

        skill_names = _prepare_review_skills(run, workspace)
        executor = _build_claude_executor()
        execute_kwargs = {}
        if skill_names:
            execute_kwargs['skill_names'] = skill_names
        result = asyncio.run(
            executor.execute(
                run_id=run.id,
                workspace=workspace,
                **execute_kwargs,
            )
        )
        output = _validate_structured_output(result.structured_output)
        _mark_succeeded(run.id, output)
        logger.info('Code review execution succeeded: run_id=%s', run.id)
    except Exception as exc:
        error_message = _execution_error_message(exc)
        _mark_failed(run.id, error_message)
        logger.error(
            'Code review execution failed: run_id=%s error_type=%s',
            run.id,
            type(exc).__name__,
        )
    finally:
        if workspace is not None:
            _cleanup_run_workspace(run.id, workspace)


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


def _build_gitlab_client() -> GitLabClient:
    return GitLabClient(
        base_url=settings.AI_REVIEW_GITLAB_BASE_URL,
        token=settings.AI_REVIEW_GITLAB_BOT_TOKEN,
    )


def _resolve_review_base_sha(
    gitlab_client: GitLabClient,
    run: CodeReviewRun,
) -> str:
    candidates = gitlab_client.list_merge_requests(
        project_id=run.project_id,
        source_branch=run.ref,
    )
    matching = [
        candidate
        for candidate in candidates
        if isinstance(candidate.get('sha'), str)
        and candidate['sha'].lower() == run.sha.lower()
    ]
    if len(matching) != 1:
        raise GitLabError(
            'Expected exactly one open merge request for the review SHA.'
        )

    merge_request = gitlab_client.get_merge_request(
        project_id=run.project_id,
        mr_iid=matching[0]['iid'],
    )
    if (
        merge_request.get('state') != 'opened'
        or merge_request.get('source_branch') != run.ref
        or not isinstance(merge_request.get('sha'), str)
        or merge_request['sha'].lower() != run.sha.lower()
    ):
        raise GitLabError('The merge request no longer matches the review request.')

    diff_refs = merge_request.get('diff_refs')
    if not isinstance(diff_refs, dict):
        raise GitLabError('The merge request diff refs are unavailable.')

    base_sha = diff_refs.get('base_sha')
    head_sha = diff_refs.get('head_sha')
    if (
        not isinstance(base_sha, str)
        or not base_sha.strip()
        or not isinstance(head_sha, str)
        or head_sha.lower() != run.sha.lower()
    ):
        raise GitLabError('The merge request diff refs do not match the review SHA.')
    return base_sha


def _build_claude_executor() -> ClaudeCodeExecutor:
    """按当前代码模型选择创建本次评审使用的执行器。"""
    config = get_effective_model_config(SelectionCategory.CODE)
    credential_variable = (
        'ANTHROPIC_AUTH_TOKEN'
        if config.protocol == LLMProvider.Protocol.ANTHROPIC_COMPATIBLE
        else 'ANTHROPIC_API_KEY'
    )
    env = {
        credential_variable: config.api_key,
        'ANTHROPIC_BASE_URL': config.base_url,
    }

    return ClaudeCodeExecutor(
        model=config.model_key,
        env=env,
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
    if isinstance(exc, SkillExportError):
        return 'Review Skill configuration or package is unavailable.'
    if isinstance(exc, GitLabError):
        return 'Code repository preparation failed.'
    if isinstance(exc, ClaudeCodeError):
        return f'Claude Code execution failed ({exc.code}).'
    if isinstance(exc, ModelConfigurationError):
        return 'Code model configuration is unavailable.'
    if isinstance(exc, OSError):
        return 'Review workspace preparation failed.'
    if isinstance(exc, ValueError):
        return 'Review configuration or result validation failed.'
    return 'Code review execution failed.'


def _prepare_review_skills(run: CodeReviewRun, workspace: Path) -> list[str]:
    """读取配置表，把已发布 Skill 复制到工作区的项目级 .claude/skills/ 下。"""
    configs = list(
        CodeReviewConfigEntry.objects.select_related('skill')
        .order_by('skill__name')[:MAX_REVIEW_SKILLS]
    )
    skills_root = workspace / '.claude' / 'skills'
    snapshot = []
    names = []

    for config in configs:
        package = export_skill_files(config.skill.name)
        name = package['name']
        skill_dir = skills_root / name
        for relative_path, content in package['files'].items():
            target = _resolve_skill_target(skill_dir, relative_path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        snapshot.append({'name': name, 'version': package['version']})
        names.append(name)

    CodeReviewRun.objects.filter(pk=run.id).update(
        skills=snapshot, updated_at=timezone.now()
    )
    run.skills = snapshot
    return names


def _resolve_skill_target(skill_dir: Path, relative_path: str) -> Path:
    if (
        not relative_path
        or '\x00' in relative_path
        or '\\' in relative_path
        or PureWindowsPath(relative_path).is_absolute()
    ):
        raise ValueError('Invalid review Skill file path.')
    posix_path = PurePosixPath(relative_path)
    if posix_path.is_absolute() or '..' in posix_path.parts:
        raise ValueError('Invalid review Skill file path.')

    resolved_root = skill_dir.resolve()
    target = (skill_dir / Path(*posix_path.parts)).resolve()
    if resolved_root not in target.parents:
        raise ValueError('Review Skill file escapes its skill directory.')
    return target


def _cleanup_run_workspace(run_id: int, workspace: Path) -> None:
    """Run 到达终态并落库后清理整个 workspace（含项目级 Skill）。"""
    now = timezone.now()
    root = Path(settings.AI_REVIEW_WORKSPACE_ROOT).expanduser().resolve()
    resolved = workspace.resolve()
    if root not in resolved.parents:
        CodeReviewWorkspace.objects.filter(run_id=run_id).update(
            status=CodeReviewWorkspace.Status.CLEANUP_FAILED,
            cleanup_error='Workspace path is outside the configured root.',
            updated_at=now,
        )
        logger.warning(
            'Code review workspace cleanup refused outside root: run_id=%s',
            run_id,
        )
        return

    try:
        shutil.rmtree(resolved)
    except FileNotFoundError:
        pass
    except OSError as exc:
        CodeReviewWorkspace.objects.filter(run_id=run_id).update(
            status=CodeReviewWorkspace.Status.CLEANUP_FAILED,
            cleanup_error='Workspace cleanup failed.',
            updated_at=now,
        )
        logger.warning(
            'Code review workspace cleanup failed: run_id=%s error_type=%s',
            run_id,
            type(exc).__name__,
        )
        return

    CodeReviewWorkspace.objects.filter(run_id=run_id).update(
        status=CodeReviewWorkspace.Status.CLEANED,
        cleaned_at=now,
        cleanup_error='',
        updated_at=now,
    )


def dispatch_code_review(run_id) -> bool:
    """投递评审任务，并保存对应的 Celery 任务 ID。"""
    try:
        result = execute_code_review.apply_async(
            kwargs={'run_id': run_id},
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
