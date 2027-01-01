"""内置 Skill：源码以单个 Markdown 文件随仓库提交在 backend/data/system/skills/ 下。

不写入数据库、不生成持久化 ZIP；列表、下载与发现接口在读取时直接合并/读取源码文件。
"""

import logging
from datetime import datetime, timezone
from pathlib import Path

from django.conf import settings

from . import storage, validators

logger = logging.getLogger(__name__)

# 新增内置 Skill 时在这里登记，并修改 version；filename 相对 backend/data/system/skills/
BUILTIN_SKILLS = {
    'shared-memory': {
        'filename': 'shared-memory.md',
        'version': '1.0.0',
        'tags': ['builtin', 'mcp', 'memory'],
    },
    'knowledge-base': {
        'filename': 'knowledge-base.md',
        'version': '1.0.0',
        'tags': ['builtin', 'mcp', 'knowledge'],
    },
}


def get_builtin_root() -> Path:
    configured = getattr(settings, 'SKILL_HUB_BUILTIN_DIR', None)
    if configured:
        return Path(configured)
    return Path(settings.BASE_DIR) / 'data' / 'system' / 'skills'


def is_builtin_name(name) -> bool:
    return name in BUILTIN_SKILLS


def get_builtin_skill(name):
    """读取并校验一个内置 Skill，返回内容字节与元数据；缺失或非法返回 None。"""
    meta = BUILTIN_SKILLS.get(name)
    if meta is None:
        return None

    root = get_builtin_root().resolve()
    path = (root / meta['filename']).resolve()
    if path == root or root not in path.parents:
        logger.warning('Built-in Skill path escapes root: name=%s', name)
        return None

    try:
        content = path.read_bytes()
        mtime = path.stat().st_mtime
    except OSError:
        logger.warning('Built-in Skill file unreadable: name=%s', name)
        return None

    parsed = validators.parse_skill_md(content)
    if not parsed.valid or parsed.name != name:
        logger.warning(
            'Built-in Skill validation failed: name=%s errors=%s',
            name,
            [issue.as_dict() for issue in parsed.errors],
        )
        return None

    timestamp = datetime.fromtimestamp(mtime, tz=timezone.utc).isoformat()
    return {
        'name': name,
        'description': parsed.description,
        'version': str(meta['version']),
        'tags': list(meta.get('tags') or []),
        'content': content,
        'size_bytes': len(content),
        'sha256': storage.sha256_hex(content),
        'updated_at': timestamp,
    }


def iter_builtin_skills():
    items = []
    for name in sorted(BUILTIN_SKILLS):
        item = get_builtin_skill(name)
        if item is not None:
            items.append(item)
    return items


def _matches(item, keyword='', tags=None):
    if keyword:
        lowered = keyword.lower()
        if lowered not in item['name'].lower() and lowered not in item['description'].lower():
            return False
    for tag in tags or []:
        if tag not in item['tags']:
            return False
    return True


def list_builtin_list_items(keyword='', tags=None):
    """返回与 SkillListSerializer 结构一致的列表 dict 列表。"""
    result = []
    for item in iter_builtin_skills():
        if not _matches(item, keyword=keyword, tags=tags):
            continue
        result.append(
            {
                'id': f'builtin-{item["name"]}',
                'name': item['name'],
                'description': item['description'],
                'current_version': item['version'],
                'source_type': 'skill_md',
                'version_count': 1,
                'tags': item['tags'],
                'size_bytes': item['size_bytes'],
                'sha256': item['sha256'],
                'file_count': 1,
                'status': 'ready',
                'owner': None,
                'can_manage': False,
                'kind': 'builtin',
                'download_path': f'/api/skill-hub/skills/{item["name"]}/download/',
                'created_at': item['updated_at'],
                'updated_at': item['updated_at'],
            }
        )
    return result


def get_builtin_version_item(name):
    item = get_builtin_skill(name)
    if item is None:
        return None
    return {
        'version': item['version'],
        'description': item['description'],
        'source_type': 'skill_md',
        'original_filename': f'{item["name"]}.md',
        'size_bytes': item['size_bytes'],
        'file_count': 1,
        'sha256': item['sha256'],
        'files': ['SKILL.md'],
        'status': 'ready',
        'uploaded_by': None,
        'created_at': item['updated_at'],
        'is_current': True,
        'download_path': f'/api/skill-hub/skills/{item["name"]}/download/',
    }
