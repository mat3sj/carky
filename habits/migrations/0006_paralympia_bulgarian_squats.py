from decimal import Decimal

from django.db import migrations

# Mr. Paralympia's Bulgarian split squat. Its players see it by its points even without tracking it.
BULGARIAN_SQUATS = {
    'category': 'sport',
    'name_cs': 'Bulharský dřep',
    'name_en': 'Bulgarian split squat',
    'step': Decimal(5),
    'goal_direction': 'at_least',
    'goal_target': Decimal(20),
    'goal_period': 'day',
    'paralympia_key': 'bulgariansquats',
}


def add_activity(apps, schema_editor):
    Activity = apps.get_model('habits', 'Activity')
    # Next to squats, which share its order and sort after it by name.
    squats = Activity.objects.filter(paralympia_key='squats').first()
    Activity.objects.get_or_create(
        name_cs=BULGARIAN_SQUATS['name_cs'],
        defaults={**BULGARIAN_SQUATS, 'order': squats.order if squats else 1000},
    )


def remove_activity(apps, schema_editor):
    apps.get_model('habits', 'Activity').objects \
        .filter(name_cs=BULGARIAN_SQUATS['name_cs'], created_by=None) \
        .delete()


class Migration(migrations.Migration):
    dependencies = [
        ('habits', '0005_gym_log'),
    ]

    operations = [
        migrations.RunPython(add_activity, remove_activity),
    ]
