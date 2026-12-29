from django.conf import settings
from django.contrib.postgres.indexes import GinIndex
from django.db import models
from django.db.models import Q
from pgvector.django import VectorField

from apps.system_setting.models import EMBEDDING_DIMENSIONS


class MemoryDocument(models.Model):
    class VectorizationStatus(models.TextChoices):
        PENDING = 'pending', 'Pending'
        PROCESSING = 'processing', 'Processing'
        READY = 'ready', 'Ready'
        FAILED = 'failed', 'Failed'

    title = models.CharField(max_length=200)
    content = models.TextField()
    content_hash = models.CharField(max_length=64)
    tags = models.JSONField(default=list, blank=True)
    platform = models.CharField(max_length=128, blank=True, default='')
    scope = models.CharField(max_length=32, default='shared')
    owner_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='memory_documents',
    )
    version = models.PositiveIntegerField(default=1)
    active_version = models.PositiveIntegerField(default=0)
    vectorization_status = models.CharField(
        max_length=16,
        choices=VectorizationStatus.choices,
        default=VectorizationStatus.PENDING,
    )
    chunk_count = models.PositiveIntegerField(default=0)
    error_message = models.CharField(max_length=500, blank=True, default='')
    status = models.CharField(max_length=16, default='active')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'memory_documents'
        ordering = ('-updated_at', '-id')
        constraints = [
            models.CheckConstraint(
                condition=Q(vectorization_status__in=('pending', 'processing', 'ready', 'failed')),
                name='mem_doc_vec_status_valid',
            ),
            models.CheckConstraint(
                condition=Q(version__gte=1, active_version__gte=0),
                name='mem_doc_versions_valid',
            ),
        ]
        indexes = [
            models.Index(fields=['status', 'platform'], name='mem_doc_status_platform_idx'),
            models.Index(fields=['scope'], name='mem_doc_scope_idx'),
            models.Index(fields=['-updated_at'], name='mem_doc_updated_at_idx'),
            GinIndex(fields=['tags'], name='mem_doc_tags_gin_idx'),
        ]

    def __str__(self):
        return f'{self.id}: {self.title}'


class MemoryChunk(models.Model):
    document = models.ForeignKey(
        MemoryDocument,
        on_delete=models.CASCADE,
        related_name='chunks',
    )
    version = models.PositiveIntegerField()
    chunk_index = models.PositiveIntegerField()
    content = models.TextField()
    source_meta = models.JSONField(default=dict, blank=True)
    embedding = VectorField(dimensions=EMBEDDING_DIMENSIONS)
    embedding_model = models.ForeignKey(
        'system_setting.LLMModel',
        on_delete=models.PROTECT,
        related_name='memory_chunks',
    )
    embedding_profile_hash = models.CharField(max_length=64)

    class Meta:
        db_table = 'memory_chunks'
        ordering = ('document_id', 'chunk_index')
        constraints = [
            models.UniqueConstraint(
                fields=['document', 'chunk_index'],
                name='uniq_mem_chunk_doc_idx',
            ),
            models.CheckConstraint(
                condition=Q(chunk_index__gte=0),
                name='mem_chunk_index_valid',
            ),
            models.CheckConstraint(
                condition=Q(version__gte=1),
                name='mem_chunk_version_valid',
            ),
        ]
        indexes = [
            models.Index(
                fields=['embedding_profile_hash', 'document'],
                name='mem_chunk_profile_doc_idx',
            ),
        ]

    def __str__(self):
        return f'{self.document_id}#chunk-{self.chunk_index}'
