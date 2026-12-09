from django.apps import AppConfig


class HabitsConfig(AppConfig):
    name = 'habits'

    def ready(self):
        from habits import signals  # noqa: F401 (connects the receivers)
