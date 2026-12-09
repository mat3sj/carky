from decimal import Decimal

from django.db import migrations

# (category, Czech name, English name, unit or 'yes/no' for a tick, step, default goal or None, on for new users,
# Mr. Paralympia key). A goal is (direction, target, period).
ACTIVITIES = [
    ('sport', 'Kliky', 'Push-ups', '', 5, ('at_least', 50, 'day'), True, 'pushups'),
    ('sport', 'Dřepy', 'Squats', '', 5, ('at_least', 50, 'day'), True, 'squats'),
    ('sport', 'Sedy-lehy', 'Sit-ups', '', 5, ('at_least', 20, 'day'), True, 'situps'),
    ('sport', 'Shyby', 'Pull-ups', '', 1, ('at_least', 5, 'day'), True, 'pullups'),
    ('sport', 'Běh', 'Running', 'km', '0.5', ('at_least', 10, 'week'), True, 'running'),
    ('sport', 'Sportovní aktivita', 'Exercise', 'min', 15, ('at_least', 150, 'week'), True, ''),
    ('sport', 'Kroky', 'Steps', '', 1000, ('at_least', 8000, 'day'), True, ''),
    ('sport', 'Plank', 'Plank', 's', 15, ('at_least', 60, 'day'), False, ''),
    ('sport', 'Protahování', 'Stretching', 'min', 5, ('at_least', 30, 'week'), False, ''),
    ('sport', 'Chůze', 'Walking', 'km', '0.5', None, False, ''),
    ('sport', 'Kolo', 'Cycling', 'km', 1, None, False, ''),
    ('sport', 'Plavání', 'Swimming', 'yes/no', None, ('at_least', 1, 'week'), False, ''),
    ('sport', 'Otužování', 'Cold exposure', 'yes/no', None, ('at_least', 2, 'week'), False, ''),
    ('lifestyle', 'Voda', 'Water', 'l', '0.25', ('at_least', 2, 'day'), True, ''),
    ('lifestyle', 'Káva', 'Coffee', '', 1, ('at_most', 2, 'day'), True, ''),
    ('lifestyle', 'Slazené nápoje', 'Sugary drinks', '', 1, ('at_most', 0, 'day'), True, ''),
    ('lifestyle', 'Sladké pochutiny', 'Sweets', '', 1, ('at_most', 1, 'day'), True, ''),
    ('lifestyle', 'Slané pochutiny', 'Salty snacks', '', 1, ('at_most', 1, 'day'), True, ''),
    ('lifestyle', 'Spánek', 'Sleep', 'h', '0.5', ('at_least', 7, 'day'), True, ''),
    ('lifestyle', 'Alkohol', 'Alcohol', '', 1, ('at_most', 3, 'week'), False, ''),
    ('lifestyle', 'Ovoce a zelenina', 'Fruit and vegetables', '', 1, ('at_least', 5, 'day'), False, ''),
    ('lifestyle', 'Čas na mobilu', 'Screen time', 'h', '0.5', ('at_most', 2, 'day'), False, ''),
    ('lifestyle', 'Venku na denním světle', 'Outside in daylight', 'min', 15, ('at_least', 30, 'day'), False, ''),
    ('lifestyle', 'V posteli do 23:00', 'In bed by 11 pm', 'yes/no', None, ('at_least', 5, 'week'), False, ''),
    ('lifestyle', 'Váha', 'Weight', 'kg', '0.1', None, False, ''),
    ('hygiene', 'Čištění obličeje', 'Face cleansing', '', 1, ('at_least', 2, 'day'), True, ''),
    ('hygiene', 'Mezizubní kartáček', 'Interdental brush', 'yes/no', None, ('at_least', 1, 'day'), True, ''),
    ('hygiene', 'Nehty na rukou', 'Fingernails', 'yes/no', None, ('at_least', 3, 'month'), True, ''),
    ('hygiene', 'Nehty na nohou', 'Toenails', 'yes/no', None, ('at_least', 1, 'month'), True, ''),
    ('hygiene', 'Čištění zubů', 'Brushing teeth', '', 1, ('at_least', 2, 'day'), False, ''),
    ('hygiene', 'Vitamíny a léky', 'Vitamins and pills', 'yes/no', None, ('at_least', 1, 'day'), False, ''),
    ('home', 'Mytí nádobí', 'Dishes', 'yes/no', None, ('at_least', 5, 'week'), True, ''),
    ('home', 'Úklid koupelny', 'Bathroom cleaning', 'yes/no', None, ('at_least', 1, 'week'), True, ''),
    ('home', 'Vysávání', 'Vacuuming', 'yes/no', None, ('at_least', 1, 'week'), True, ''),
    ('home', 'Výměna povlečení', 'Bed linen', 'yes/no', None, ('at_least', 2, 'month'), False, ''),
    ('home', 'Praní prádla', 'Laundry', 'yes/no', None, ('at_least', 2, 'week'), False, ''),
    ('home', 'Zalít květiny', 'Watering plants', 'yes/no', None, ('at_least', 2, 'week'), False, ''),
    ('home', 'Vynést tříděný odpad', 'Recycling out', 'yes/no', None, ('at_least', 1, 'week'), False, ''),
    ('home', 'Úklid lednice', 'Cleaning the fridge', 'yes/no', None, ('at_least', 1, 'month'), False, ''),
    ('mind', 'Čtení', 'Reading', 'min', 10, ('at_least', 20, 'day'), False, ''),
    ('mind', 'Meditace', 'Meditation', 'min', 5, ('at_least', 10, 'day'), False, ''),
    ('mind', 'Cizí jazyk', 'Foreign language', 'min', 15, ('at_least', 60, 'week'), False, ''),
    ('mind', 'Deník', 'Journal', 'yes/no', None, None, False, ''),
    ('mind', 'Den bez sociálních sítí', 'Day without social media', 'yes/no', None, ('at_least', 1, 'week'), False, ''),
    ('mind', 'Nálada 1–5', 'Mood 1–5', '', 1, None, False, ''),
]


def create_activities(apps, schema_editor):
    Activity = apps.get_model('habits', 'Activity')
    for order, (category, name_cs, name_en, unit, step, goal, is_default, key) in enumerate(ACTIVITIES):
        is_yes_no = unit == 'yes/no'
        direction, target, period = goal or ('', None, 'day')
        Activity.objects.create(
            category=category,
            name_cs=name_cs,
            name_en=name_en,
            is_yes_no=is_yes_no,
            unit='' if is_yes_no else unit,
            step=Decimal(1) if is_yes_no else Decimal(str(step)),
            goal_direction=direction,
            goal_target=Decimal(str(target)) if target is not None else None,
            goal_period=period,
            is_default=is_default,
            paralympia_key=key,
            order=order,
        )


def delete_activities(apps, schema_editor):
    apps.get_model('habits', 'Activity').objects.filter(created_by=None).delete()


class Migration(migrations.Migration):
    dependencies = [
        ('habits', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(create_activities, delete_activities),
    ]
