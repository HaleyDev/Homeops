import hashlib
import logging
from typing import Any
from django.conf import settings
from utils.gitlab import GitLabClient, GitLabError
from ..models import CodeReviewRun


logger = logging.getLogger(__name__)


SUMMARY_MARKER = '<!-- homeops-ai-review:summary -->'


FINDING_MARKER_PREFIX = '<!-- homeops-ai-review:finding:'


MAX_NOTE_BODY_LENGTH = 60_000


def write_back_review_comments(run: CodeReviewRun) -> dict[str, Any]:
    """把指定 Run 的结果回写为 1 条总评 Note 与 N 条行内问题评论，返回回调状态字典。"""
    if run.status != CodeReviewRun.Status.SUCCEEDED:
        return {'status': 'failed', 'reason': 'Review run has not succeeded.'}

    try:
        with _build_gitlab_client() as gitlab_client:
            mr_iid = _find_target_merge_request_iid(gitlab_client, run)
            if mr_iid is None:
                return {
                    'status': 'failed',
                    'reason': 'Open merge request not found or ambiguous.',
                }

            merge_request = gitlab_client.get_merge_request(
                project_id=run.project_id,
                mr_iid=mr_iid,
            )
            current_sha = merge_request.get('sha')
            if (
                isinstance(current_sha, str)
                and current_sha
                and current_sha.lower() != run.sha.lower()
            ):
                logger.info(
                    'Stale review write-back skipped: run_id=%s run_sha=%s mr_head_sha=%s',
                    run.id,
                    run.sha[:12],
                    current_sha[:12],
                )
                # 返回 success + skipped=True，避免已过期流水线的 CI comment Job 报错
                return {
                    'status': 'success',
                    'skipped': True,
                    'reason': 'Merge request head has advanced.',
                    'mr_iid': mr_iid,
                    'posted_findings': 0,
                    'inline_findings': 0,
                    'fallback_findings': 0,
                    'skipped_findings': 0,
                    'deleted_findings': 0,
                }

            existing_notes = gitlab_client.list_merge_request_notes(
                project_id=run.project_id,
                mr_iid=mr_iid,
            )
            summary_note_id = _collect_summary_note_id(existing_notes)

            # 总结评论：已有则原地更新，否则新建一条
            summary_body = _format_summary_comment(run)
            if summary_note_id is not None:
                gitlab_client.update_merge_request_note(
                    project_id=run.project_id,
                    mr_iid=mr_iid,
                    note_id=summary_note_id,
                    body=summary_body,
                )
            else:
                gitlab_client.create_merge_request_note(
                    project_id=run.project_id,
                    mr_iid=mr_iid,
                    body=summary_body,
                )

            # 清理上一轮本系统写的问题评论（不碰人工评论），保证 MR 只展示最新一轮结果
            deleted_findings = _delete_previous_finding_comments(
                gitlab_client,
                project_id=run.project_id,
                mr_iid=mr_iid,
            )

            diff_refs = merge_request.get('diff_refs')

            # 问题评论：优先按行号挂到行内 Discussion；行号不在 diff 等情况降级为普通 Note。
            # 只对同一轮内部重复指纹去重，新一轮总是覆盖旧一轮的问题评论。
            posted_findings = 0
            inline_findings = 0
            fallback_findings = 0
            skipped_findings = 0
            seen_fingerprints: set[str] = set()
            findings = run.findings if isinstance(run.findings, list) else []
            for index, finding in enumerate(findings, start=1):
                if not isinstance(finding, dict):
                    finding = {'message': str(finding)}
                fingerprint = _finding_fingerprint(finding)
                if fingerprint in seen_fingerprints:
                    skipped_findings += 1
                    continue

                position = _build_discussion_position(finding, diff_refs)
                if position is not None:
                    try:
                        gitlab_client.create_merge_request_discussion(
                            project_id=run.project_id,
                            mr_iid=mr_iid,
                            body=_format_finding_discussion_body(index, finding, fingerprint),
                            position=position,
                        )
                        inline_findings += 1
                        seen_fingerprints.add(fingerprint)
                        posted_findings += 1
                        continue
                    except GitLabError:
                        logger.warning(
                            'Inline discussion rejected, falling back to note: run_id=%s finding_index=%s',
                            run.id,
                            index,
                        )

                gitlab_client.create_merge_request_note(
                    project_id=run.project_id,
                    mr_iid=mr_iid,
                    body=_format_finding_comment(index, finding, fingerprint),
                )
                fallback_findings += 1
                seen_fingerprints.add(fingerprint)
                posted_findings += 1

        logger.info(
            'AI review comments written back: run_id=%s mr_iid=%s inline=%s fallback=%s skipped=%s deleted=%s',
            run.id,
            mr_iid,
            inline_findings,
            fallback_findings,
            skipped_findings,
            deleted_findings,
        )
        return {
            'status': 'success',
            'mr_iid': mr_iid,
            'posted_findings': posted_findings,
            'inline_findings': inline_findings,
            'fallback_findings': fallback_findings,
            'skipped_findings': skipped_findings,
            'deleted_findings': deleted_findings,
        }
    except Exception as exc:
        logger.warning(
            'GitLab review comment write-back failed: run_id=%s error_type=%s',
            run.id,
            type(exc).__name__,
        )
        return {'status': 'failed', 'reason': 'GitLab comment write-back failed.'}


def _build_gitlab_client() -> GitLabClient:
    return GitLabClient(
        base_url=settings.AI_REVIEW_GITLAB_BASE_URL,
        token=settings.AI_REVIEW_GITLAB_BOT_TOKEN,
    )


def _find_target_merge_request_iid(
    gitlab_client: GitLabClient,
    run: CodeReviewRun,
) -> int | None:
    """优先匹配与评审 SHA 一致的开放 MR；分支后续有新提交时退回唯一开放 MR。"""
    candidates = gitlab_client.list_merge_requests(
        project_id=run.project_id,
        source_branch=run.ref,
    )
    open_candidates = [
        item
        for item in candidates
        if isinstance(item.get('iid'), int)
        and not isinstance(item.get('iid'), bool)
        and item['iid'] > 0
        and item.get('state', 'opened') == 'opened'
    ]
    if not open_candidates:
        return None

    exact_sha_matches = [
        item
        for item in open_candidates
        if isinstance(item.get('sha'), str)
        and item['sha'].lower() == run.sha.lower()
    ]
    if len(exact_sha_matches) == 1:
        return exact_sha_matches[0]['iid']
    if len(open_candidates) == 1:
        return open_candidates[0]['iid']
    return None


def _collect_summary_note_id(notes: list[dict]) -> int | None:
    """从 MR 已有评论中定位本系统写的总结评论 ID。"""
    for note in notes:
        if not isinstance(note, dict) or note.get('system'):
            continue
        body = note.get('body')
        note_id = note.get('id')
        if (
            isinstance(body, str)
            and SUMMARY_MARKER in body
            and isinstance(note_id, int)
            and not isinstance(note_id, bool)
            and note_id > 0
        ):
            return note_id
    return None


def _is_finding_note_body(body: Any) -> bool:
    if not isinstance(body, str):
        return False
    for line in body.splitlines():
        stripped = line.strip()
        if stripped.startswith(FINDING_MARKER_PREFIX) and stripped.endswith('-->'):
            return True
    return False


def _valid_note_id(note: Any) -> int | None:
    if not isinstance(note, dict) or note.get('system'):
        return None
    note_id = note.get('id')
    if isinstance(note_id, int) and not isinstance(note_id, bool) and note_id > 0:
        return note_id
    return None


def _delete_previous_finding_comments(
    gitlab_client: GitLabClient,
    *,
    project_id: int,
    mr_iid: int,
) -> int:
    """删除本系统上一轮发的行内讨论评论与普通问题评论，返回成功删除条数。"""
    deleted_note_ids: set[int] = set()
    deleted_count = 0

    for discussion in gitlab_client.list_merge_request_discussions(
        project_id=project_id,
        mr_iid=mr_iid,
    ):
        if not isinstance(discussion, dict):
            continue
        discussion_id = discussion.get('id')
        if not isinstance(discussion_id, str) or not discussion_id:
            continue
        for note in discussion.get('notes') or []:
            note_id = _valid_note_id(note)
            if note_id is None or note_id in deleted_note_ids:
                continue
            if not _is_finding_note_body(note.get('body')):
                continue
            try:
                gitlab_client.delete_merge_request_discussion_note(
                    project_id=project_id,
                    mr_iid=mr_iid,
                    discussion_id=discussion_id,
                    note_id=note_id,
                )
                deleted_note_ids.add(note_id)
                deleted_count += 1
            except GitLabError as exc:
                logger.warning(
                    'Delete previous discussion note failed: note_id=%s error=%s',
                    note_id,
                    type(exc).__name__,
                )

    for note in gitlab_client.list_merge_request_notes(
        project_id=project_id,
        mr_iid=mr_iid,
    ):
        note_id = _valid_note_id(note)
        if note_id is None or note_id in deleted_note_ids:
            continue
        if not _is_finding_note_body(note.get('body')):
            continue
        try:
            gitlab_client.delete_merge_request_note(
                project_id=project_id,
                mr_iid=mr_iid,
                note_id=note_id,
            )
            deleted_count += 1
        except GitLabError as exc:
            logger.warning(
                'Delete previous finding note failed: note_id=%s error=%s',
                note_id,
                type(exc).__name__,
            )
    return deleted_count


def _finding_fingerprint(finding: dict) -> str:
    """按文件位置与问题描述生成稳定指纹，不受评论序号影响。"""
    file_path = str(finding.get('file_path') or finding.get('file') or '-')
    line_start = finding.get('line_start') or finding.get('new_line') or ''
    line_end = finding.get('line_end') or line_start
    message = str(finding.get('message') or finding.get('title') or '').strip()
    raw = f'{file_path}\n{line_start}\n{line_end}\n{message}'
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()[:16]


def _truncate_note_body(body: str) -> str:
    """限制单条评论长度，避免超出 GitLab 正文上限。"""
    if len(body) <= MAX_NOTE_BODY_LENGTH:
        return body
    return f'{body[: MAX_NOTE_BODY_LENGTH - 30]}\n\n...(content truncated)'


def _format_summary_comment(run: CodeReviewRun) -> str:
    """拼装一条汇总评论，包含总结、建议与问题条数统计。"""
    summary = str(run.summary or '').strip() or 'No summary provided.'
    suggestions = str(run.suggestions or '').strip()
    findings = run.findings if isinstance(run.findings, list) else []

    parts = [
        SUMMARY_MARKER,
        '## AI Code Review',
        '',
        f'评审提交：`{run.sha[:12]}`',
        '',
        summary,
        '',
        f'共发现 **{len(findings)}** 个问题，具体见对应代码行的行内评论（无法定位行号的见单独评论）。',
    ]
    if suggestions:
        parts.extend(['', '### 改进建议', '', suggestions])
    return _truncate_note_body('\n'.join(parts))


def _build_discussion_position(finding: dict, diff_refs) -> dict | None:
    """根据 finding 行号与 MR diff_refs 构造 GitLab text position；参数不齐返回 None。"""
    if not isinstance(diff_refs, dict):
        return None
    shas = [diff_refs.get(key) for key in ('base_sha', 'start_sha', 'head_sha')]
    if not all(isinstance(sha, str) and sha for sha in shas):
        return None
    file_path = finding.get('file_path') or finding.get('file')
    line_start = finding.get('line_start') or finding.get('new_line')
    if not isinstance(file_path, str) or not file_path.strip():
        return None
    if not isinstance(line_start, int) or isinstance(line_start, bool) or line_start < 1:
        return None
    return {
        'position_type': 'text',
        'base_sha': shas[0],
        'start_sha': shas[1],
        'head_sha': shas[2],
        'new_path': file_path,
        'new_line': line_start,
    }


def _format_finding_discussion_body(index: int, finding: dict, fingerprint: str) -> str:
    """拼装行内评论正文，行号由 GitLab position 承担，不再重复拼路径标题。"""
    severity = str(finding.get('severity') or 'info').upper()
    message = str(finding.get('message') or finding.get('title') or '').strip()
    if not message:
        message = 'No description provided.'
    suggestion = str(finding.get('suggestion') or '').strip()

    parts = [
        f'{FINDING_MARKER_PREFIX}{fingerprint} -->',
        f'**#{index} [{severity}]** {message}',
    ]
    if suggestion:
        fence = '~~~' if '```' in suggestion else '```'
        parts.extend(['', '**修改建议：**', '', f'{fence}', suggestion, fence])
    return _truncate_note_body('\n'.join(parts))


def _format_finding_comment(index: int, finding: dict, fingerprint: str) -> str:
    """拼装单条问题评论，隐藏指纹标记放在首行用于幂等去重。"""
    severity = str(finding.get('severity') or 'info').upper()
    file_path = str(finding.get('file_path') or finding.get('file') or '-')
    line_start = finding.get('line_start') or finding.get('new_line')
    line_end = finding.get('line_end') or line_start
    location = file_path
    if isinstance(line_start, int) and line_start > 0:
        location += f':{line_start}'
        if isinstance(line_end, int) and line_end > line_start:
            location += f'-{line_end}'

    message = str(finding.get('message') or finding.get('title') or '').strip()
    if not message:
        message = 'No description provided.'
    suggestion = str(finding.get('suggestion') or '').strip()

    parts = [
        f'{FINDING_MARKER_PREFIX}{fingerprint} -->',
        f'**#{index} [{severity}]** `{location}`',
        '',
        message,
    ]
    if suggestion:
        fence = '~~~' if '```' in suggestion else '```'
        parts.extend(['', '**修改建议：**', '', f'{fence}', suggestion, fence])
    return _truncate_note_body('\n'.join(parts))
