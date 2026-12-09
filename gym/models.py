"""The gym log: exercises everyone shares, and each user's workouts, one a day, made of sets."""
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import formats
from django.utils.translation import gettext_lazy as _

from habits.amounts import plain
from habits.models import Activity, NamedInTwoLanguages, Record

WEIGHT = 'weight'
BODYWEIGHT = 'bodyweight'
TIME = 'time'
KIND_CHOICES = [
    (WEIGHT, _('weight × reps')),
    (BODYWEIGHT, _('bodyweight reps, optionally with extra weight')),
    (TIME, _('time in seconds')),
]


def kg(number):
    return f'{formats.number_format(plain(number))} kg'


class Exercise(NamedInTwoLanguages, models.Model):
    MUSCLE_GROUP_CHOICES = [
        ('chest', _('Chest')),
        ('back', _('Back')),
        ('legs', _('Legs')),
        ('shoulders', _('Shoulders')),
        ('arms', _('Arms')),
        ('core', _('Core')),
    ]
    name_cs = models.CharField(_('name in Czech'), max_length=60, unique=True)
    name_en = models.CharField(_('name in English'), max_length=60, blank=True)
    muscle_group = models.CharField(_('muscle group'), max_length=10, choices=MUSCLE_GROUP_CHOICES)
    kind = models.CharField(_('what is logged'), max_length=10, choices=KIND_CHOICES, default=WEIGHT)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_exercises',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name_cs']

    def __str__(self):
        return self.name


class Workout(models.Model):
    """A user's training on a day: its sets in the order they were done, and a note."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='workouts')
    date = models.DateField(_('date'))
    note = models.TextField(_('note'), blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-date']
        constraints = [
            models.UniqueConstraint(fields=['user', 'date'], name='unique_workout'),
        ]

    def __str__(self):
        return f'{self.user} {self.date}'

    @property
    def version(self):
        """Tells the page whether its unsaved draft was made from what is saved now."""
        return self.updated_at.isoformat() if self.pk else ''


class Set(models.Model):
    """Weight and reps, reps (with extra weight on top of the body's, if any) or seconds, by the exercise's kind."""
    workout = models.ForeignKey(Workout, on_delete=models.CASCADE, related_name='sets')
    # Protected: deleting an exercise from the list would delete everyone's history of it.
    exercise = models.ForeignKey(Exercise, on_delete=models.PROTECT, related_name='sets')
    position = models.PositiveSmallIntegerField()
    weight = models.DecimalField(_('kg'), max_digits=5, decimal_places=2, null=True, blank=True)
    reps = models.PositiveSmallIntegerField(_('reps'), null=True, blank=True)
    seconds = models.PositiveIntegerField(_('seconds'), null=True, blank=True)

    class Meta:
        ordering = ['position']

    def __str__(self):
        return self.text

    @property
    def text(self):
        """60 kg × 8, 12, +10 kg × 6 or 45 s."""
        kind = self.exercise.kind
        if kind == TIME:
            return f'{self.seconds} s'
        if kind == BODYWEIGHT:
            return f'+{kg(self.weight)} × {self.reps}' if self.weight else str(self.reps)
        return f'{kg(self.weight or 0)} × {self.reps}'

    @property
    def estimated_max(self):
        """The weight it would take for one rep, by Epley's formula: weight × (1 + reps / 30)."""
        weight = self.weight or Decimal(0)
        if not self.reps or self.reps == 1:
            return weight
        return (weight * (1 + Decimal(self.reps) / 30)).quantize(Decimal('0.1'))

    @property
    def measure(self):
        """What makes one set better than another: the estimated one-rep max, reps for bodyweight, or seconds."""
        kind = self.exercise.kind
        if kind == TIME:
            return self.seconds or 0
        if kind == BODYWEIGHT:
            return self.reps or 0
        return self.estimated_max

    @property
    def volume(self):
        """Weight × reps; only exercises with weights have one."""
        if self.exercise.kind != WEIGHT:
            return Decimal(0)
        return (self.weight or 0) * (self.reps or 0)


def tick_off_gym_activity(user, date, has_workout):
    """The gym activity counts the days with a workout, so its goals, the overview and the checklist see them."""
    activity = Activity.objects.filter(is_gym_log=True).first()
    if activity is None:
        return
    if has_workout:
        Record.objects.update_or_create(user=user, activity=activity, date=date, defaults={'value': 1})
    else:
        Record.objects.filter(user=user, activity=activity, date=date).delete()
