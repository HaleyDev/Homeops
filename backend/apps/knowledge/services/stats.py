from django.db.models import Count

from ..models import KnowledgeBase, KnowledgeDocument, KnowledgeDocumentChunk


def get_knowledge_stats_summary() -> dict:
    status_counts = {status: 0 for status in KnowledgeDocument.Status.values}
    for row in KnowledgeDocument.objects.values('status').annotate(count=Count('id')):
        status_counts[row['status']] = row['count']

    return {
        'knowledge_base_count': KnowledgeBase.objects.count(),
        'document_count': sum(status_counts.values()),
        'chunk_count': KnowledgeDocumentChunk.objects.count(),
        'status_counts': status_counts,
    }
