from decimal import Decimal

from django.db import migrations, models

# Mr. Paralympia's new exercises. Its players see them by its points even without tracking them.
PLANK_KEY = 'plank'
DIPS = {
    'category': 'sport',
    'name_cs': 'Kliky na bradlech',
    'name_en': 'Dips',
    'step': Decimal(1),
    'goal_direction': 'at_least',
    'goal_target': Decimal(10),
    'goal_period': 'day',
    'paralympia_key': 'dips',
}


def add_keys(apps, schema_editor):
    Activity = apps.get_model('habits', 'Activity')
    Activity.objects.filter(name_cs='Plank', created_by=None, paralympia_key='').update(paralympia_key=PLANK_KEY)
    # Next to pull-ups, which share its order and sort after it by name.
    pullups = Activity.objects.filter(paralympia_key='pullups').first()
    Activity.objects.get_or_create(
        name_cs=DIPS['name_cs'],
        defaults={**DIPS, 'order': pullups.order if pullups else 1000},
    )


def remove_keys(apps, schema_editor):
    Activity = apps.get_model('habits', 'Activity')
    Activity.objects.filter(paralympia_key=PLANK_KEY, created_by=None).update(paralympia_key='', paralympia_points=None)
    Activity.objects.filter(name_cs=DIPS['name_cs'], created_by=None).delete()


class Migration(migrations.Migration):
    dependencies = [
        ('habits', '0003_paralympia_rules'),
    ]

    operations = [
        migrations.AlterField(
            model_name='activity',
            name='paralympia_key',
            field=models.SlugField(
                blank=True,
                help_text='Exercise key in Mr. Paralympia (pushups, squats, situps, pullups, dips, plank, running); '
                          'syncs both ways.',
                max_length=20,
                verbose_name='Mr. Paralympia exercise',
            ),
        ),
        migrations.RunPython(add_keys, remove_keys),
    ]
