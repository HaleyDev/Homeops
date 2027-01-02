"""Platform overview statistics orchestrated from public domain services."""


def get_skill_overview_stats() -> dict:
    from apps.skill_hub.services import get_skill_stats_summary

    return get_skill_stats_summary()


def get_mcp_overview_stats() -> dict:
    from apps.mcp_gateway.services import list_registered_mcp_apps

    domains = [
        {
            'domain_key': item['domain_key'],
            'display_name': item['display_name'],
            'tool_count': item['tool_count'],
        }
        for item in list_registered_mcp_apps()
    ]
    return {
        'domain_count': len(domains),
        'tool_count': sum(item['tool_count'] for item in domains),
        'domains': domains,
    }


def get_code_review_overview_stats(days: int = 14) -> dict:
    from apps.ai_review.services import get_code_review_stats_summary

    return get_code_review_stats_summary(days=days)


def get_knowledge_overview_stats() -> dict:
    from apps.knowledge.services import get_knowledge_stats_summary

    return get_knowledge_stats_summary()


def get_memory_overview_stats() -> dict:
    from apps.memory.services import get_memory_stats_summary

    return get_memory_stats_summary()

