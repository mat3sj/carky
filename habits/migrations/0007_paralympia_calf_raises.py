from decimal import Decimal

from django.db import migrations, models

# Mr. Paralympia's calf raises. Its players see them by its points even without tracking them.
CALF_RAISES = {
    'category': 'sport',
    'name_cs': 'Výpony',
    'name_en': 'Calf raises',
    'step': Decimal(5),
    'goal_direction': 'at_least',
    'goal_target': Decimal(30),
    'goal_period': 'day',
    'paralympia_key': 'calfraises',
}


def add_activity(apps, schema_editor):
    Activity = apps.get_model('habits', 'Activity')
    # Next to squats, which share its order.
    squats = Activity.objects.filter(paralympia_key='squats').first()
    Activity.objects.get_or_create(
        name_cs=CALF_RAISES['name_cs'],
        defaults={**CALF_RAISES, 'order': squats.order if squats else 1000},
    )


def remove_activity(apps, schema_editor):
    apps.get_model('habits', 'Activity').objects \
        .filter(name_cs=CALF_RAISES['name_cs'], created_by=None) \
        .delete()


class Migration(migrations.Migration):
    dependencies = [
        ("habits", "0006_paralympia_bulgarian_squats"),
    ]

    operations = [
        migrations.AddField(
            model_name="activity",
            name="paralympia_whole_points",
            field=models.BooleanField(default=False, editable=False),
        ),
        migrations.RunPython(add_activity, remove_activity),
    ]
