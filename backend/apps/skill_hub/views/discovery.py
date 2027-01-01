import mimetypes
from django.http import HttpResponse, JsonResponse
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView
from .. import builtin, services, storage
from ..models import Skill
from .base import _get_skill


class DiscoveryIndexView(APIView):
    """Agent Skills Discovery 索引：动态构造，无静态文件。"""

    permission_classes = [AllowAny]

    def get(self, request):
        items = [
            {
                'name': item['name'],
                'description': item['description'],
                'files': ['SKILL.md'],
            }
            for item in builtin.iter_builtin_skills()
        ]
        builtin_names = {item['name'] for item in items}
        skills = Skill.objects.prefetch_related('versions').order_by('name')
        for skill in skills:
            if skill.name in builtin_names:
                continue
            published = services.published_version(skill)
            if published is None:
                continue
            items.append(
                {
                    'name': skill.name,
                    'description': published.description,
                    'files': published.files,
                }
            )
        return JsonResponse({'skills': items})


class DiscoveryFileView(APIView):
    """按发布版本返回 SKILL.md 或资源文件，路径必须命中 files 清单。"""

    permission_classes = [AllowAny]

    def get(self, request, name, file_path='SKILL.md'):
        if builtin.is_builtin_name(name):
            if file_path != 'SKILL.md':
                raise NotFound('File not found.')
            item = builtin.get_builtin_skill(name)
            if item is None:
                raise NotFound('Skill not found or has no downloadable version.')
            response = HttpResponse(
                item['content'], content_type='text/markdown; charset=utf-8'
            )
            response['ETag'] = f'"{item["sha256"]}"'
            response['Cache-Control'] = 'public, max-age=60'
            return response

        skill = _get_skill(name)
        published = services.published_version(skill)
        if published is None:
            raise NotFound('Skill not found or has no downloadable version.')
        if file_path not in published.files:
            raise NotFound('File not found.')
        content = storage.read_entry(published.storage_key, skill.name, file_path)
        if content is None:
            raise NotFound('File not found.')
        if file_path == 'SKILL.md':
            content_type = 'text/markdown; charset=utf-8'
        else:
            content_type = (
                mimetypes.guess_type(file_path)[0] or 'application/octet-stream'
            )
        response = HttpResponse(content, content_type=content_type)
        response['ETag'] = f'"{published.sha256}"'
        response['Cache-Control'] = 'public, max-age=60'
        return response
