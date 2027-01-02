from __future__ import annotations

import base64
import os
import re
import subprocess
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import gitlab
from gitlab.exceptions import GitlabError as GitLabSDKError


class GitLabError(RuntimeError):
    """Raised when a GitLab API or Git operation fails."""


class GitLabClient:
    """Code Review 首版所需的 GitLab API 与只读 Git 操作。"""

    COMMIT_SHA_PATTERN = re.compile(r'^(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})$')
    COMMIT_STATES = {
        'pending',
        'running',
        'success',
        'failed',
        'canceled',
        'skipped',
    }
    PER_PAGE = 100

    def __init__(
        self,
        base_url: str,
        token: str,
        *,
        timeout_seconds: float = 30,
        git_timeout_seconds: float = 300,
    ):
        if not base_url.strip():
            raise ValueError('base_url must not be empty.')
        if not token:
            raise ValueError('token must not be empty.')
        if timeout_seconds <= 0 or git_timeout_seconds <= 0:
            raise ValueError(
                'timeout_seconds and git_timeout_seconds must be greater than 0.'
            )

        gitlab_url = base_url.rstrip('/').removesuffix('/api/v4')
        self.base_url = f'{gitlab_url}/api/v4'
        self.timeout_seconds = timeout_seconds
        self.git_timeout_seconds = git_timeout_seconds
        self._token = token
        self._client = gitlab.Gitlab(
            url=gitlab_url,
            private_token=token,
            timeout=timeout_seconds,
            per_page=self.PER_PAGE,
            retry_transient_errors=False,
        )

    def close(self) -> None:
        self._client.session.close()

    def __enter__(self) -> 'GitLabClient':
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()

    def checkout_repository(
        self,
        project_id: int,
        target_dir: str,
        commit_sha: str,
    ) -> None:
        """Clone/Fetch 仓库并检出指定 Commit，供 Worker 只读审查。"""
        self._validate_commit_sha(commit_sha)
        if not target_dir.strip():
            raise ValueError('target_dir must not be empty.')

        with self._handle_api_errors():
            project = self._get_project(project_id)
        clone_url = project.attributes.get('http_url_to_repo')
        if not isinstance(clone_url, str) or not clone_url:
            raise GitLabError(
                'The GitLab project response is missing http_url_to_repo.'
            )

        target = Path(target_dir)
        if target.exists():
            if not target.is_dir() or not (target / '.git').exists():
                raise GitLabError(
                    'target_dir already exists but is not a Git working tree.'
                )
            remote_url = self._run_git(
                ['config', '--get', 'remote.origin.url'], cwd=target
            ).strip()
            if self._normalize_repository_url(remote_url) != self._normalize_repository_url(
                clone_url
            ):
                raise GitLabError(
                    'The origin of target_dir does not match the current '
                    'GitLab project.'
                )
            self._run_git(
                ['fetch', '--prune', 'origin'], cwd=target, authenticated=True
            )
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            self._run_git(
                ['clone', '--no-checkout', clone_url, str(target)],
                authenticated=True,
            )

        self._run_git(['checkout', '--detach', commit_sha], cwd=target)
        actual_sha = self._run_git(['rev-parse', 'HEAD'], cwd=target).strip()
        if actual_sha.lower() != commit_sha.lower():
            raise GitLabError(
                'The checked-out HEAD does not match the requested commit.'
            )

    def get_repository_diff(
        self,
        repository_dir: str,
        base_sha: str,
        head_sha: str,
    ) -> str:
        self._validate_commit_sha(base_sha)
        self._validate_commit_sha(head_sha)
        if not repository_dir.strip():
            raise ValueError('repository_dir must not be empty.')

        return self._run_git(
            [
                'diff',
                '--no-color',
                '--no-ext-diff',
                '--no-textconv',
                '--find-renames',
                base_sha,
                head_sha,
            ],
            cwd=Path(repository_dir),
        )

    def get_merge_request(self, project_id: int, mr_iid: int) -> dict[str, Any]:
        with self._handle_api_errors():
            project = self._get_project(project_id, lazy=True)
            merge_request = project.mergerequests.get(mr_iid)
            return dict(merge_request.attributes)

    def list_merge_requests(
        self,
        project_id: int,
        *,
        state: str = 'opened',
        source_branch: str | None = None,
        target_branch: str | None = None,
    ) -> list[dict[str, Any]]:
        params = {
            key: value
            for key, value in {
                'state': state,
                'source_branch': source_branch,
                'target_branch': target_branch,
            }.items()
            if value is not None
        }
        with self._handle_api_errors():
            project = self._get_project(project_id, lazy=True)
            merge_requests = project.mergerequests.list(
                iterator=True,
                **params,
            )
            return [dict(item.attributes) for item in merge_requests]

    def create_merge_request_note(
        self,
        project_id: int,
        mr_iid: int,
        body: str,
    ) -> dict[str, Any]:
        self._validate_note_body(body)
        with self._handle_api_errors():
            project = self._get_project(project_id, lazy=True)
            merge_request = project.mergerequests.get(mr_iid, lazy=True)
            note = merge_request.notes.create({'body': body})
            return dict(note.attributes)

    def update_merge_request_note(
        self,
        project_id: int,
        mr_iid: int,
        note_id: int,
        body: str,
    ) -> dict[str, Any]:
        self._validate_note_body(body)
        with self._handle_api_errors():
            project = self._get_project(project_id, lazy=True)
            merge_request = project.mergerequests.get(mr_iid, lazy=True)
            note = merge_request.notes.get(note_id, lazy=True)
            note.body = body
            note.save()
            return dict(note.attributes)

    def create_merge_request_discussion(
        self,
        project_id: int,
        mr_iid: int,
        body: str,
        position: dict[str, Any],
    ) -> dict[str, Any]:
        """在 MR 的指定代码行创建行内评论（Discussion），position 需包含 diff_refs 的 SHA。"""
        self._validate_note_body(body)
        with self._handle_api_errors():
            project = self._get_project(project_id, lazy=True)
            merge_request = project.mergerequests.get(mr_iid, lazy=True)
            discussion = merge_request.discussions.create(
                {'body': body, 'position': position}
            )
            return dict(discussion.attributes)

    def list_merge_request_notes(
        self,
        project_id: int,
        mr_iid: int,
    ) -> list[dict[str, Any]]:
        """分页拉取 MR 的全部评论，供回写评论前查询已有标记做幂等去重。"""
        with self._handle_api_errors():
            project = self._get_project(project_id, lazy=True)
            merge_request = project.mergerequests.get(mr_iid, lazy=True)
            notes = merge_request.notes.list(iterator=True)
            return [dict(note.attributes) for note in notes]

    def delete_merge_request_note(
        self,
        project_id: int,
        mr_iid: int,
        note_id: int,
    ) -> None:
        """删除 MR 普通 Note。"""
        with self._handle_api_errors():
            project = self._get_project(project_id, lazy=True)
            merge_request = project.mergerequests.get(mr_iid, lazy=True)
            merge_request.notes.delete(note_id)

    def list_merge_request_discussions(
        self,
        project_id: int,
        mr_iid: int,
    ) -> list[dict[str, Any]]:
        """分页拉取 MR 全部 Discussion（含行内评论串），返回原始 attributes 字典。"""
        with self._handle_api_errors():
            project = self._get_project(project_id, lazy=True)
            merge_request = project.mergerequests.get(mr_iid, lazy=True)
            discussions = merge_request.discussions.list(iterator=True)
            return [dict(item.attributes) for item in discussions]

    def delete_merge_request_discussion_note(
        self,
        project_id: int,
        mr_iid: int,
        discussion_id: str,
        note_id: int,
    ) -> None:
        """删除指定 Discussion 下的某条 Note；单条讨论删净后 GitLab 自动移除讨论。"""
        with self._handle_api_errors():
            project = self._get_project(project_id, lazy=True)
            merge_request = project.mergerequests.get(mr_iid, lazy=True)
            discussion = merge_request.discussions.get(
                discussion_id,
                lazy=True,
            )
            discussion.notes.delete(note_id)

    def set_commit_status(
        self,
        project_id: int,
        sha: str,
        *,
        state: str,
        context: str = 'ai/review',
        description: str | None = None,
        target_url: str | None = None,
        ref: str | None = None,
    ) -> dict[str, Any]:
        self._validate_commit_sha(sha)
        if state not in self.COMMIT_STATES:
            raise ValueError(f'Unsupported commit status state: {state}.')
        if not context.strip():
            raise ValueError('context must not be empty.')

        payload = {
            key: value
            for key, value in {
                'state': state,
                'name': context,
                'description': description,
                'target_url': target_url,
                'ref': ref,
            }.items()
            if value is not None
        }
        with self._handle_api_errors():
            project = self._get_project(project_id, lazy=True)
            commit = project.commits.get(sha, lazy=True)
            status = commit.statuses.create(payload)
            return dict(status.attributes)

    def _get_project(self, project_id: int, *, lazy: bool = False):
        return self._client.projects.get(project_id, lazy=lazy)

    @contextmanager
    def _handle_api_errors(self):
        try:
            yield
        except GitLabSDKError as exc:
            detail = self._sanitize(str(exc))[:500]
            status_code = getattr(exc, 'response_code', None)
            if status_code is not None:
                message = f'GitLab API returned HTTP {status_code}: {detail}'
            else:
                message = f'GitLab API request failed: {detail}'
            raise GitLabError(message) from exc

    def _run_git(
        self,
        args: list[str],
        *,
        cwd: Path | None = None,
        authenticated: bool = False,
    ) -> str:
        env = None
        if authenticated:
            env = os.environ.copy()
            basic_credentials = base64.b64encode(
                f'oauth2:{self._token}'.encode()
            ).decode('ascii')
            env['GIT_TERMINAL_PROMPT'] = '0'
            env['GIT_CONFIG_COUNT'] = '1'
            env['GIT_CONFIG_KEY_0'] = 'http.extraHeader'
            env['GIT_CONFIG_VALUE_0'] = (
                f'Authorization: Basic {basic_credentials}'
            )

        try:
            result = subprocess.run(
                ['git', *args],
                cwd=cwd,
                env=env,
                capture_output=True,
                text=True,
                timeout=self.git_timeout_seconds,
                check=False,
            )
        except FileNotFoundError as exc:
            raise GitLabError(
                'Git is not installed in the current environment.'
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise GitLabError(
                f'Git {args[0]} timed out after {self.git_timeout_seconds} seconds.'
            ) from exc

        if result.returncode != 0:
            detail = self._sanitize(result.stderr or result.stdout)[:1000]
            raise GitLabError(f'Git {args[0]} failed: {detail}')
        return result.stdout

    @staticmethod
    def _validate_commit_sha(sha: str) -> None:
        if not GitLabClient.COMMIT_SHA_PATTERN.fullmatch(sha):
            raise ValueError(
                'commit_sha must be a full 40- or 64-character commit SHA.'
            )

    @staticmethod
    def _validate_note_body(body: str) -> None:
        if not body.strip():
            raise ValueError('The note body must not be empty.')

    @staticmethod
    def _normalize_repository_url(url: str) -> str:
        return url.rstrip('/').removesuffix('.git')

    def _sanitize(self, value: str) -> str:
        basic_credentials = base64.b64encode(
            f'oauth2:{self._token}'.encode()
        ).decode('ascii')
        return value.replace(self._token, '***').replace(basic_credentials, '***')
