import structlog
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from backend.api import ok

logger = structlog.get_logger(__name__)


class GitLabJobWebhookView(APIView):
    """最简 Job Hook 接收端：只校验并打印代码相关字段。

    Secret 校验、事件去重、入库和 Celery 投递按设计文档后续补充，
    当前阶段不执行任何耗时操作。
    """

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        payload = request.data
        commit = payload.get('commit') or {}
        data = {
            'project_id': payload.get('project_id'),
            'ref': payload.get('ref'),
            'sha': payload.get('sha'),
            'checkout_sha': payload.get('checkout_sha'),
            'commit_message': commit.get('message'),
            'commit_author': commit.get('author_name'),
        }

        missing = [key for key in ('project_id', 'ref', 'sha') if not data[key]]
        if missing:
            raise ValidationError({key: 'This field is required.' for key in missing})

        logger.info('gitlab_job_hook_received', **data)
        return ok(data=data)
