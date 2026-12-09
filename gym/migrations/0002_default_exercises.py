from django.db import migrations

# (muscle group, Czech name, English name, kind)
EXERCISES = [
    ('chest', 'Bench press', 'Bench press', 'weight'),
    ('chest', 'Tlaky s jednoručkami na šikmé lavici', 'Incline dumbbell press', 'weight'),
    ('chest', 'Rozpažky s jednoručkami', 'Dumbbell fly', 'weight'),
    ('chest', 'Kliky', 'Push-ups', 'bodyweight'),
    ('chest', 'Dipy', 'Dips', 'bodyweight'),
    ('back', 'Mrtvý tah', 'Deadlift', 'weight'),
    ('back', 'Přítahy činky v předklonu', 'Barbell row', 'weight'),
    ('back', 'Přítahy jednoručky', 'Dumbbell row', 'weight'),
    ('back', 'Stahování horní kladky', 'Lat pulldown', 'weight'),
    ('back', 'Přítahy spodní kladky vsedě', 'Seated cable row', 'weight'),
    ('back', 'Shyby', 'Pull-ups', 'bodyweight'),
    ('legs', 'Dřep s činkou', 'Barbell squat', 'weight'),
    ('legs', 'Rumunský mrtvý tah', 'Romanian deadlift', 'weight'),
    ('legs', 'Leg press', 'Leg press', 'weight'),
    ('legs', 'Výpady', 'Lunges', 'weight'),
    ('legs', 'Předkopávání', 'Leg extension', 'weight'),
    ('legs', 'Zakopávání', 'Leg curl', 'weight'),
    ('legs', 'Hip thrust', 'Hip thrust', 'weight'),
    ('legs', 'Výpony na lýtka', 'Calf raise', 'weight'),
    ('shoulders', 'Tlaky nad hlavu', 'Overhead press', 'weight'),
    ('shoulders', 'Tlaky s jednoručkami vsedě', 'Seated dumbbell press', 'weight'),
    ('shoulders', 'Upažování', 'Lateral raise', 'weight'),
    ('shoulders', 'Face pull', 'Face pull', 'weight'),
    ('arms', 'Bicepsový zdvih s činkou', 'Barbell curl', 'weight'),
    ('arms', 'Bicepsový zdvih s jednoručkami', 'Dumbbell curl', 'weight'),
    ('arms', 'Kladiva', 'Hammer curl', 'weight'),
    ('arms', 'Stahování kladky na triceps', 'Triceps pushdown', 'weight'),
    ('arms', 'Francouzský tlak', 'Skull crusher', 'weight'),
    ('core', 'Zkracovačky na kladce', 'Cable crunch', 'weight'),
    ('core', 'Zvedání nohou ve visu', 'Hanging leg raise', 'bodyweight'),
    ('core', 'Plank', 'Plank', 'time'),
    ('core', 'Boční plank', 'Side plank', 'time'),
]


def create_exercises(apps, schema_editor):
    Exercise = apps.get_model('gym', 'Exercise')
    Exercise.objects.bulk_create(
        Exercise(muscle_group=muscle_group, name_cs=name_cs, name_en=name_en, kind=kind)
        for muscle_group, name_cs, name_en, kind in EXERCISES
    )


def delete_exercises(apps, schema_editor):
    apps.get_model('gym', 'Exercise').objects.filter(created_by=None).delete()


class Migration(migrations.Migration):
    dependencies = [
        ('gym', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(create_exercises, delete_exercises),
    ]
