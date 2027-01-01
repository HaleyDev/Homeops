from django.db import models


class MCPDomainExposure(models.Model):
    domain_key = models.SlugField(max_length=50, unique=True)
    enabled = models.BooleanField(default=True)
    exposed_tools = models.JSONField(default=list, blank=True)
    description = models.CharField(max_length=300, blank=True, default='')
    created_by = models.ForeignKey(
        'accounts.User',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='created_mcp_domain_exposures',
    )
    updated_by = models.ForeignKey(
        'accounts.User',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='updated_mcp_domain_exposures',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'mcp_domain_exposures'
        ordering = ['id']

    def __str__(self):
        return f'{self.domain_key} (enabled={self.enabled})'
