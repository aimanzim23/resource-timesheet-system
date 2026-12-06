from django.apps import AppConfig


class AccountsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'accounts'

    def ready(self):
        # Importing registers the signal receivers. Done here, not at module
        # level, because apps must be fully loaded first.
        from . import signals  # noqa: F401
