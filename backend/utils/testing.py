from django.core.exceptions import ImproperlyConfigured
from django.db import connections
from django.test import TransactionTestCase


def ensure_test_database(using='default'):
    """Refuse destructive test operations unless connected to a test_* database."""
    current_name = str(connections[using].settings_dict.get('NAME') or '')
    if not current_name.startswith('test_'):
        raise ImproperlyConfigured(
            f'Refusing destructive test operation on non-test database {current_name!r}. '
            'Run tests via manage.py test.'
        )
    return current_name


class SafeTransactionTestCase(TransactionTestCase):
    """TransactionTestCase that never flushes a non-test database."""

    def setUp(self):
        ensure_test_database()
        super().setUp()

    def _fixture_teardown(self):
        ensure_test_database()
        super()._fixture_teardown()
