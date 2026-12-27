"""What people track (activities), what they aim for (goals, kept over time) and what they did (records)."""
import datetime
from decimal import ROUND_FLOOR

from django.conf import settings
from django.db import models
from django.utils.translation import get_language
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

from habits.amounts import format_amount

AT_LEAST = 'at_least'
AT_MOST = 'at_most'
DIRECTION_CHOICES = [
    ('', _('no goal')),
    (AT_LEAST, _('at least')),
    (AT_MOST, _('at most')),
]
DAY = 'day'
WEEK = 'week'
MONTH = 'month'
PERIOD_CHOICES = [
    (DAY, _('a day')),
    (WEEK, _('a week')),
    (MONTH, _('a month')),
]


class NamedInTwoLanguages:
    """A thing named in Czech and, optionally, in English."""

    @property
    def name(self):
        if get_language() == 'en':
            return self.name_en or self.name_cs
        return self.name_cs


class ActivityQuerySet(models.QuerySet):
    def visible_to(self, user):
        """The shared activities and the user's private ones; someone else's private activity doesn't exist for them."""
        return self.filter(models.Q(is_private=False) | models.Q(created_by=user))


class Activity(NamedInTwoLanguages, models.Model):
    CATEGORY_CHOICES = [
        ('sport', _('Sport')),
        ('lifestyle', _('Lifestyle')),
        ('hygiene', _('Hygiene')),
        ('home', _('Household')),
        ('mind', _('Mind')),
    ]

    category = models.CharField(_('category'), max_length=10, choices=CATEGORY_CHOICES)
    # Unique among the shared activities, and among each user's private ones.
    name_cs = models.CharField(_('name in Czech'), max_length=60)
    name_en = models.CharField(_('name in English'), max_length=60, blank=True)
    is_yes_no = models.BooleanField(_('done or not'), default=False, help_text='A tick instead of a number.')
    unit = models.CharField(_('unit'), max_length=10, blank=True)
    step = models.DecimalField(_('step'), max_digits=7, decimal_places=2, default=1)
    # The default goal, for users who haven't set their own.
    goal_direction = models.CharField(_('default goal'), max_length=8, choices=DIRECTION_CHOICES, blank=True)
    goal_target = models.DecimalField(_('default target'), max_digits=9, decimal_places=2, null=True, blank=True)
    goal_period = models.CharField(_('default period'), max_length=5, choices=PERIOD_CHOICES, default=DAY)
    is_default = models.BooleanField(_('tracked by new users'), default=False)
    paralympia_key = models.SlugField(
        _('Mr. Paralympia exercise'),
        max_length=20,
        blank=True,
        help_text='Exercise key in Mr. Paralympia (pushups, squats, situps, pullups, dips, plank, running); '
                  'syncs both ways.',
    )
    # Set by the sync while the exercise is in Mr. Paralympia's current challenge, None otherwise.
    paralympia_points = models.DecimalField(
        _('Mr. Paralympia points per unit'),
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
        editable=False,
    )
    # Set by the sync: Mr. Paralympia rounds a day's points for the exercise down to whole points.
    paralympia_whole_points = models.BooleanField(default=False, editable=False)
    # Ticked off by the gym log (the gym app) on the days with a workout, never by hand.
    is_gym_log = models.BooleanField(_('gym log'), default=False, editable=False)
    order = models.PositiveSmallIntegerField(_('order'), default=1000)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_activities',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    # Only its author sees it; the others can't switch it on, and may add a shared activity of the same name.
    is_private = models.BooleanField(_('only for its author'), default=False)
    trackers = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name='tracked_activities', blank=True)
    # Mr. Paralympia players who don't do the exercise: it stays off for them, and the sync doesn't switch it on.
    hidden_by = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name='hidden_activities', blank=True)

    objects = ActivityQuerySet.as_manager()

    class Meta:
        verbose_name_plural = 'activities'
        ordering = ['order', 'name_cs']
        constraints = [
            models.UniqueConstraint(
                fields=['name_cs'],
                condition=models.Q(is_private=False),
                name='unique_shared_activity_name',
            ),
            models.UniqueConstraint(
                fields=['created_by', 'name_cs'],
                condition=models.Q(is_private=True),
                name='unique_private_activity_name',
            ),
            models.CheckConstraint(
                condition=models.Q(goal_direction='') | models.Q(goal_target__isnull=False),
                name='activity_goal_has_target',
            ),
        ]

    def __str__(self):
        return self.name

    def paralympia_points_for(self, value):
        """A day's Mr. Paralympia points for the value, rounded down where it counts whole points only."""
        points = value * self.paralympia_points
        return points.to_integral_value(rounding=ROUND_FLOOR) if self.paralympia_whole_points else points

    @property
    def decimal_places(self):
        """Mr. Paralympia takes whole repetitions, metres, seconds and minutes, and kilometres to one decimal place."""
        if self.paralympia_key:
            return 1 if self.unit == 'km' else 0
        return 2

    def can_be_renamed_by(self, user):
        """Its author renames it while it is theirs alone: only for them, or shared and nobody else has used it."""
        if self.created_by_id is None or self.created_by_id != user.id:
            return False
        if self.is_private:
            return True
        return not self.trackers.exclude(pk=user.pk).exists() and not self.records.exclude(user=user).exists()

    @property
    def default_goal(self):
        return Goal(
            activity=self,
            direction=self.goal_direction,
            target=self.goal_target,
            period=self.goal_period,
        )


class Goal(models.Model):
    """A user's goal for an activity from a day on. A new goal never rewrites how the days before it went."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='goals')
    activity = models.ForeignKey(Activity, on_delete=models.CASCADE, related_name='goals')
    valid_from = models.DateField(_('valid from'))
    direction = models.CharField(_('goal'), max_length=8, choices=DIRECTION_CHOICES, blank=True)
    target = models.DecimalField(_('target'), max_digits=9, decimal_places=2, null=True, blank=True)
    period = models.CharField(_('period'), max_length=5, choices=PERIOD_CHOICES, default=DAY)

    class Meta:
        ordering = ['-valid_from']
        constraints = [
            models.UniqueConstraint(fields=['user', 'activity', 'valid_from'], name='unique_goal'),
            models.CheckConstraint(
                condition=models.Q(direction='') | models.Q(target__isnull=False),
                name='goal_has_target',
            ),
        ]

    def __str__(self):
        if not self.direction:
            return gettext('no goal')
        if self.direction == AT_MOST and self.target == 0:
            return gettext('none at all')
        if self.activity.is_yes_no and self.direction == AT_LEAST and self.period == DAY and self.target == 1:
            return gettext('every day')
        amount = format_amount(self.target, self.activity)
        return f'{self.get_direction_display()} {amount} {self.get_period_display()}'

    def is_met(self, total):
        return total >= self.target if self.direction == AT_LEAST else total <= self.target

    def is_same_as(self, other):
        return (self.direction, self.target, self.period) == (other.direction, other.target, other.period)


class Record(models.Model):
    """How much of an activity a user did on a day; a zero stays, so the sync can tell a deletion from nothing."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='records')
    activity = models.ForeignKey(Activity, on_delete=models.CASCADE, related_name='records')
    date = models.DateField(_('date'))
    value = models.DecimalField(_('value'), max_digits=9, decimal_places=2)
    # The value Mr. Paralympia had at the last sync, to tell which side changed since.
    synced_value = models.DecimalField(max_digits=9, decimal_places=2, null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-date']
        constraints = [
            models.UniqueConstraint(fields=['user', 'activity', 'date'], name='unique_record'),
        ]

    def __str__(self):
        return f'{self.user} {self.date} {self.activity}: {self.value}'


class Challenge(models.Model):
    """Mr. Paralympia's current challenge as its sync API described it last time; one row, or none without one.

    Its players log its exercises by its rules on its days: points instead of their own goals, and no changes once
    a day is locked there.
    """

    start_date = models.DateField()
    end_date = models.DateField(null=True, help_text='The day it finished.')
    open_from = models.DateField(null=True, help_text='The first day it still takes changes for.')
    edit_days = models.PositiveSmallIntegerField()
    first_day_minimum = models.PositiveIntegerField()
    minimum_increment = models.PositiveIntegerField()
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'Mr. Paralympia {self.start_date}'

    @classmethod
    def of(cls, user):
        """The challenge whose rules apply to the user, if they play it."""
        return cls.objects.first() if user.is_paralympia_player else None

    def includes(self, date):
        return self.start_date <= date and (self.end_date is None or date <= self.end_date)

    def day_number(self, date):
        return (date - self.start_date).days + 1

    def minimum_points(self, date):
        return self.first_day_minimum + self.minimum_increment * (self.day_number(date) - 1)

    def is_locked(self, date, today):
        """Days lock at midnight, so this doesn't wait for the next sync to move open_from."""
        if not self.includes(date):
            return False
        return self.open_from is None or date < max(self.open_from, today - datetime.timedelta(days=self.edit_days))
