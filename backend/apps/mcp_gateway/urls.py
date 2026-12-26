from django.urls import path

from .views import MCPDomainListView

urlpatterns = [
    path('domains/', MCPDomainListView.as_view(), name='mcp-domain-list'),
]
