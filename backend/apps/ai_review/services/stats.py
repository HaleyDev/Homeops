"""Read-only Code Review statistics for the platform overview."""

from datetime import timedelta
from zoneinfo import ZoneInfo

from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.utils import timezone

from ..models import CodeReviewRun

ALLOWED_TREND_DAYS = (7, 14, 30)
OVERVIEW_TIMEZONE = ZoneInfo('Asia/Shanghai')


def get_code_review_stats_summary(days: int = 14) -> dict:
    """Return Code Review totals, status distribution, and a zero-filled trend."""
    if days not in ALLOWED_TREND_DAYS:
        raise ValueError('days must be one of 7, 14, or 30.')

    today_start = timezone.now().astimezone(OVERVIEW_TIMEZONE).replace(
        hour=0,
        minute=0,
        second=0,
        microsecond=0,
    )
    trend_start = today_start - timedelta(days=days - 1)
    last_7d_start = today_start - timedelta(days=6)
    status = CodeReviewRun.Status

    totals = CodeReviewRun.objects.aggregate(
        total_count=Count('id'),
        succeeded_count=Count('id', filter=Q(status=status.SUCCEEDED)),
        failed_count=Count('id', filter=Q(status=status.FAILED)),
    )
    status_counts = {value: 0 for value in status.values}
    for row in CodeReviewRun.objects.values('status').annotate(count=Count('id')):
        if row['status'] in status_counts:
            status_counts[row['status']] = row['count']

    last_7d_count = CodeReviewRun.objects.filter(
        created_at__gte=last_7d_start,
    ).count()

    finished_count = totals['succeeded_count'] + totals['failed_count']
    success_rate = (
        round(totals['succeeded_count'] * 100.0 / finished_count, 1)
        if finished_count
        else 0.0
    )

    trend = []
    buckets = {}
    for offset in range(days - 1, -1, -1):
        day = (today_start - timedelta(days=offset)).date()
        item = {'date': day.isoformat(), 'total': 0, 'succeeded': 0, 'failed': 0}
        trend.append(item)
        buckets[item['date']] = item

    rows = (
        CodeReviewRun.objects.filter(created_at__gte=trend_start)
        .annotate(day=TruncDate('created_at', tzinfo=OVERVIEW_TIMEZONE))
        .values('day', 'status')
        .annotate(count=Count('id'))
    )
    for row in rows:
        day_value = row['day']
        day_key = (
            day_value.date().isoformat()
            if hasattr(day_value, 'date')
            else day_value.isoformat()
        )
        bucket = buckets.get(day_key)
        if bucket is None:
            continue
        bucket['total'] += row['count']
        if row['status'] == status.SUCCEEDED:
            bucket['succeeded'] += row['count']
        elif row['status'] == status.FAILED:
            bucket['failed'] += row['count']

    return {
        'days': days,
        'total_count': totals['total_count'],
        'last_7d_count': last_7d_count,
        'status_counts': status_counts,
        'success_rate': success_rate,
        'trend': trend,
    }
