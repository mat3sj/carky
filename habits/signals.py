from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver

from habits.models import Activity


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def track_default_activities(sender, instance, created, raw=False, **kwargs):
    """A new user starts with the default activities switched on."""
    if created and not raw:
        instance.tracked_activities.add(*Activity.objects.filter(is_default=True, is_private=False))
