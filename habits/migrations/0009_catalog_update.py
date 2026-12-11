from decimal import Decimal

from django.db import migrations

# Clearer names for activities that were already there: (old Czech, new Czech, old English, new English).
RENAMES = [
    ('Čištění obličeje', 'Umytí obličeje', 'Face cleansing', 'Face washing'),
    ('Nehty na rukou', 'Stříhání nehtů na rukou', 'Fingernails', 'Trimming fingernails'),
    ('Nehty na nohou', 'Stříhání nehtů na nohou', 'Toenails', 'Trimming toenails'),
]
# Ticks, each next to the activity it is shown with: (category, Czech, English, goal per period, next to).
NEW_ACTIVITIES = [
    ('hygiene', 'Stříhání vlasů', 'Haircut', (1, 'month'), 'Stříhání nehtů na nohou'),
    ('home', 'Žehlení', 'Ironing', (1, 'week'), 'Praní prádla'),
]
# What a new user starts with: a day's sleep, movement, water and reading, and exercise over the week. The rest,
# Mr. Paralympia's exercises included, they switch on themselves; its players get its exercises from the sync.
DEFAULTS = ['Spánek', 'Kroky', 'Voda', 'Sportovní aktivita', 'Čtení']
OLD_DEFAULTS = [
    'Kliky', 'Dřepy', 'Sedy-lehy', 'Shyby', 'Běh', 'Sportovní aktivita', 'Kroky', 'Voda', 'Káva', 'Slazené nápoje',
    'Sladké pochutiny', 'Slané pochutiny', 'Spánek', 'Čištění obličeje', 'Mezizubní kartáček', 'Nehty na rukou',
    'Nehty na nohou', 'Mytí nádobí', 'Úklid koupelny', 'Vysávání',
]


def shared(Activity):
    return Activity.objects.filter(is_private=False, created_by=None)


def rename(Activity, renames):
    for old_cs, new_cs, old_en, new_en in renames:
        if not Activity.objects.filter(is_private=False, name_cs=new_cs).exists():
            shared(Activity).filter(name_cs=old_cs).update(name_cs=new_cs, name_en=new_en)


def set_defaults(Activity, names):
    shared(Activity).exclude(name_cs__in=names).update(is_default=False)
    shared(Activity).filter(name_cs__in=names).update(is_default=True)


def update_catalog(apps, schema_editor):
    Activity = apps.get_model('habits', 'Activity')
    rename(Activity, RENAMES)
    for category, name_cs, name_en, (target, period), next_to in NEW_ACTIVITIES:
        neighbour = Activity.objects.filter(is_private=False, name_cs=next_to).first()
        Activity.objects.get_or_create(name_cs=name_cs, is_private=False, defaults={
            'category': category,
            'name_en': name_en,
            'is_yes_no': True,
            'goal_direction': 'at_least',
            'goal_target': Decimal(target),
            'goal_period': period,
            'order': neighbour.order if neighbour else 1000,
        })
    set_defaults(Activity, DEFAULTS)


def restore_catalog(apps, schema_editor):
    Activity = apps.get_model('habits', 'Activity')
    rename(Activity, [(new_cs, old_cs, new_en, old_en) for old_cs, new_cs, old_en, new_en in RENAMES])
    shared(Activity).filter(name_cs__in=[name_cs for _category, name_cs, *_rest in NEW_ACTIVITIES]).delete()
    set_defaults(Activity, OLD_DEFAULTS)


class Migration(migrations.Migration):
    dependencies = [
        ('habits', '0008_private_activities'),
    ]

    operations = [
        migrations.RunPython(update_catalog, restore_catalog),
    ]
