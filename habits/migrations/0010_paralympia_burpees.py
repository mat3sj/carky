from decimal import Decimal

from django.db import migrations

# Mr. Paralympia's burpees. Its players see them by its points even without tracking them.
BURPEES = {
    'category': 'sport',
    'name_cs': 'Angličáky',
    'name_en': 'Burpees',
    'step': Decimal(5),
    'goal_direction': 'at_least',
    'goal_target': Decimal(20),
    'goal_period': 'day',
    'paralympia_key': 'burpees',
}


def add_activity(apps, schema_editor):
    Activity = apps.get_model('habits', 'Activity')
    # Next to push-ups, which share its order.
    pushups = Activity.objects.filter(paralympia_key='pushups').first()
    Activity.objects.get_or_create(
        name_cs=BURPEES['name_cs'],
        is_private=False,
        defaults={**BURPEES, 'order': pushups.order if pushups else 1000},
    )


def remove_activity(apps, schema_editor):
    apps.get_model('habits', 'Activity').objects \
        .filter(name_cs=BURPEES['name_cs'], is_private=False, created_by=None) \
        .delete()


class Migration(migrations.Migration):
    dependencies = [
        ('habits', '0009_catalog_update'),
    ]

    operations = [
        migrations.RunPython(add_activity, remove_activity),
    ]
