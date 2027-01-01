"""面向其他业务 App 的 Skill 已发布版本只读查询与文件导出服务。"""

from pathlib import PurePosixPath, PureWindowsPath

from .. import storage
from ..models import Skill, SkillVersion
from .lifecycle import published_version


class SkillExportError(Exception):
    """Skill 不存在、未发布或包内容不完整。"""


def get_skill_by_name(name):
    """按名称返回 Skill 对象（不存在返回 None）。"""
    if not isinstance(name, str) or not name.strip():
        return None
    return Skill.objects.select_related('published_version').filter(name=name.strip()).first()


def export_skill_files(name, version=None):
    """读取已发布 Skill 的全部包文件，返回相对路径到内容字节的映射。

    通过版本记录的 files 列表逐个读取规范化 ZIP 条目，不整包解压到磁盘。
    """
    skill = get_skill_by_name(name)
    if skill is None:
        raise SkillExportError('Skill does not exist.')

    if version is None:
        selected = published_version(skill)
    else:
        selected = skill.versions.filter(version=version).first()
    if selected is None or selected.status != SkillVersion.Status.READY:
        raise SkillExportError('Skill has no ready published version.')

    files = {}
    for relative_path in selected.files or []:
        clean_path = _validate_relative_path(relative_path)
        content = storage.read_entry(selected.storage_key, skill.name, clean_path)
        if content is None:
            raise SkillExportError('Skill package entry cannot be read.')
        files[clean_path] = content

    if 'SKILL.md' not in files:
        raise SkillExportError('Skill package is missing SKILL.md.')

    return {
        'name': skill.name,
        'version': selected.version,
        'sha256': selected.sha256,
        'files': files,
    }


def _validate_relative_path(relative_path):
    if (
        not isinstance(relative_path, str)
        or not relative_path
        or '\x00' in relative_path
    ):
        raise SkillExportError('Skill package contains an invalid file path.')
    posix_path = PurePosixPath(relative_path)
    if posix_path.is_absolute() or PureWindowsPath(relative_path).is_absolute():
        raise SkillExportError('Skill package contains an absolute file path.')
    if '..' in posix_path.parts or '\\' in relative_path:
        raise SkillExportError('Skill package file path escapes its directory.')
    normalized = str(posix_path)
    if normalized in ('', '.'):
        raise SkillExportError('Skill package file path is invalid.')
    return normalized
