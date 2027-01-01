import logging
from typing import Any

from asgiref.sync import sync_to_async
from django.contrib.auth import get_user_model
from google.adk.tools import ToolContext

from . import services
from .services.retrieval import DEFAULT_TOP_K

logger = logging.getLogger(__name__)


def _error(message: str, code: str) -> dict[str, Any]:
    return {'status': 'error', 'code': code, 'error_message': message}


def _resolve_active_user(tool_context):
    user_id = getattr(tool_context, 'user_id', None) if tool_context is not None else None
    if not user_id:
        return None
    return (
        get_user_model()
        .objects.filter(pk=user_id, is_active=True)
        .first()
    )


def _run_for_context(operation, tool_context, fn):
    user = _resolve_active_user(tool_context)
    if user is None:
        return _error(
            'Authenticated user is missing or inactive.',
            'memory_unauthenticated',
        )
    try:
        return fn(user)
    except Exception:
        logger.exception(
            'Memory local tool %s failed unexpectedly: user_id=%s',
            operation,
            user.id,
        )
        return _error(
            'Memory operation failed unexpectedly. Please try again later.',
            'memory_internal_error',
        )


async def search_memory(
    query: str | None = None,
    tags: list[str] | None = None,
    platform: str | None = None,
    top_k: int = DEFAULT_TOP_K,
    offset: int = 0,
    tool_context: ToolContext = None,
) -> dict[str, Any]:
    """检索共享记忆并返回去重后的完整文档（不是孤立分块片段）。

    两种用法：
    1. 语义检索：传入非空 query，匹配文档向量切片后按文档聚合，返回整篇最新 Markdown；
       可同时传 tags（任一标签命中即可，OR）和/或 platform（精确匹配）做前置过滤。
    2. 元数据直查：不传 query（或空字符串），仅按 tags 和/或 platform 过滤获取整篇文档。

    Args:
        query: 可选自然语言检索问题（最长 1000 字符）。
        tags: 可选标签列表，文档含任一标签即匹配（OR 关系）。
        platform: 可选机器/平台标识，精确匹配；留空表示不限平台。
        top_k: 最多返回多少篇文档（1~50，默认 5），按文档计数而非切片计数。
        offset: 跳过前多少篇匹配文档，用于分页（默认 0）。

    Returns:
        dict: status（'success'/'error'）、mode（'vector'/'filter'）、total 与 items。
        每篇 item 含完整 content、tags、platform、version、active_version、
        vectorization_status 和 score（向量模式下的余弦相似度）。
    """
    call = sync_to_async(
        lambda: _run_for_context(
            'search_memory',
            tool_context,
            lambda u: services.search_memory_documents(
                query=query,
                tags=tags,
                platform=platform,
                top_k=top_k,
                offset=offset,
            ),
        ),
        thread_sensitive=True,
    )
    return await call()


async def get_memory(
    ids: list[int],
    tool_context: ToolContext = None,
) -> dict[str, Any]:
    """按文档 ID 批量读取共享记忆完整正文与元数据。

    Args:
        ids: 1~50 个正整数文档 ID，按请求顺序返回，自动去重。

    Returns:
        dict: status、total、items（含完整 content）及未找到的 missing_ids。
    """
    call = sync_to_async(
        lambda: _run_for_context(
            'get_memory',
            tool_context,
            lambda u: services.get_memory_documents(ids=ids),
        ),
        thread_sensitive=True,
    )
    return await call()


async def create_memory(
    title: str,
    content: str,
    tags: list[str] | None = None,
    platform: str | None = None,
    tool_context: ToolContext = None,
) -> dict[str, Any]:
    """新建一篇共享记忆文档并自动触发后台向量化。

    保存前先用 search_memory 检查是否已有同主题文档；已有相近文档应改用
    update_memory 更新，避免重复建档。归属用户自动绑定为当前登录用户。

    Args:
        title: 文档标题（必填，去空格后 1~200 字符）。
        content: 完整 Markdown 正文（必填，非空），不要写入真实密码或 Token。
        tags: 可选标签列表（最多 20 个，每个不超过 50 字符）。
        platform: 可选机器/平台标识（不超过 128 字符），通用经验留空。

    Returns:
        dict: status='success' 与 item（含 id 和最新 vectorization_status），
        或 status='error' 与英文 code、error_message。
    """
    call = sync_to_async(
        lambda: _run_for_context(
            'create_memory',
            tool_context,
            lambda u: services.create_memory_for_agent(
                user=u,
                title=title,
                content=content,
                tags=tags,
                platform=platform,
            ),
        ),
        thread_sensitive=True,
    )
    return await call()


async def update_memory(
    id: int,
    title: str | None = None,
    content: str | None = None,
    tags: list[str] | None = None,
    platform: str | None = None,
    tool_context: ToolContext = None,
) -> dict[str, Any]:
    """按 ID 更新已有共享记忆文档，正文变更后自动重新向量化。

    仅文档归属本人或管理员可更新。网页端正在编辑该文档时返回 status='locked'；
    正在向量化（processing）时拒绝修改。content 传入时为整篇替换（不是追加）。

    Args:
        id: 要更新的记忆文档 ID（必填正整数）。
        title: 新标题；不传（None）表示不修改。
        content: 新的完整 Markdown 正文（整篇替换）；不传（None）表示不修改。
        tags: 新标签列表（整体替换）；不传不修改，传 [] 清空标签。
        platform: 新平台标识；不传不修改，传 "" 清回通用（无平台）。

    Returns:
        dict: status（'success'/'locked'/'error'）与 item 或英文 code、error_message。
    """
    call = sync_to_async(
        lambda: _run_for_context(
            'update_memory',
            tool_context,
            lambda u: services.update_memory_for_agent(
                user=u,
                document_id=id,
                title=title,
                content=content,
                tags=tags,
                platform=platform,
            ),
        ),
        thread_sensitive=True,
    )
    return await call()
