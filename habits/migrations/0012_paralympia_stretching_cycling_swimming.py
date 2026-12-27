from decimal import Decimal

from django.db import migrations

NAME_2_KEY = {'Protahování': 'stretching', 'Kolo': 'cycling', 'Plavání': 'swimming'}
# Swimming was a tick; Mr. Paralympia scores it by the metre. Nobody had logged it in production.
SWIMMING_TICK = {'is_yes_no': True, 'unit': '', 'step': Decimal(1), 'goal_target': Decimal(1)}
SWIMMING_METRES = {'is_yes_no': False, 'unit': 'm', 'step': Decimal(50), 'goal_target': Decimal(1000)}


def link_exercises(apps, schema_editor):
    shared = apps.get_model('habits', 'Activity').objects.filter(is_private=False)
    shared.filter(name_cs='Plavání', is_yes_no=True).update(**SWIMMING_METRES)
    for name_cs, key in NAME_2_KEY.items():
        shared.filter(name_cs=name_cs, paralympia_key='').update(paralympia_key=key)


def unlink_exercises(apps, schema_editor):
    shared = apps.get_model('habits', 'Activity').objects.filter(is_private=False)
    shared.filter(paralympia_key__in=NAME_2_KEY.values()).update(
        paralympia_key='', paralympia_points=None, paralympia_whole_points=False,
    )
    shared.filter(name_cs='Plavání').update(**SWIMMING_TICK)


class Migration(migrations.Migration):
    dependencies = [
        ('habits', '0011_hidden_exercises'),
    ]

    operations = [
        migrations.RunPython(link_exercises, unlink_exercises),
    ]
