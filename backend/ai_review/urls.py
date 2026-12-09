from django.urls import path

from .views import GitLabJobWebhookView

urlpatterns = [
    path(
        'webhooks/gitlab/job/',
        GitLabJobWebhookView.as_view(),
        name='gitlab-job-webhook',
    ),
]
