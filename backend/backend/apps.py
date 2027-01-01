import os

from django.apps import AppConfig
from django.core.management.base import CommandError
from django.db import DEFAULT_DB_ALIAS, connections


class BackendCoreConfig(AppConfig):
    name = 'backend'

    def ready(self):
        from django.core.management.commands import flush

        if getattr(flush.Command, '_homeops_flush_guard_installed', False):
            return

        original_handle = flush.Command.handle

        def guarded_handle(command_self, *args, **options):
            database = options.get('database') or DEFAULT_DB_ALIAS
            db_name = connections[database].settings_dict.get('NAME', '')
            if (
                not str(db_name).startswith('test_')
                and os.environ.get('ALLOW_NON_TEST_DB_FLUSH') != '1'
            ):
                raise CommandError(
                    f'Refusing to flush non-test database {db_name!r}. '
                    'Set ALLOW_NON_TEST_DB_FLUSH=1 only if intentional.'
                )
            return original_handle(command_self, *args, **options)

        flush.Command.handle = guarded_handle
        flush.Command._homeops_flush_guard_installed = True
