from django.utils.functional import SimpleLazyObject

from habits.models import Activity


def gym(request):
    """Whether the menu shows the gym: for those who track the gym activity. Asked only by pages with the menu."""
    user = request.user
    return {
        'has_gym_log': SimpleLazyObject(
            lambda: user.is_authenticated and Activity.objects.filter(is_gym_log=True, trackers=user).exists()
        ),
    }
