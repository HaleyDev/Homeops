from rest_framework.views import APIView

from backend.api import ApiResponseMixin, ok

from ..permissions import IsSuperuser
from ..services import list_registered_mcp_domains


class MCPDomainListView(ApiResponseMixin, APIView):
    permission_classes = [IsSuperuser]

    def get(self, request):
        return ok(list_registered_mcp_domains())
