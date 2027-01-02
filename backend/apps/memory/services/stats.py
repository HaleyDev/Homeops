from datetime import timedelta

from django.db.models import Count, Sum
from django.utils import timezone

from ..models import MemoryDocument


def get_memory_stats_summary() -> dict:
    active_docs = MemoryDocument.objects.filter(status='active')
    platform_counts = [
        {'platform': row['platform'], 'count': row['count']}
        for row in active_docs.values('platform')
        .annotate(count=Count('id'))
        .order_by('-count', 'platform')
    ]

    last_7d_start = timezone.now() - timedelta(days=7)
    return {
        'document_count': active_docs.count(),
        'chunk_count': active_docs.aggregate(total=Sum('chunk_count'))['total'] or 0,
        'last_7d_updated_count': active_docs.filter(
            updated_at__gte=last_7d_start,
        ).count(),
        'platform_counts': platform_counts,
    }
