"""How a user's days, weeks and months went, computed from goals and records on every request."""
import collections
import dataclasses
import datetime
from decimal import Decimal

from django.db.models import Max

from habits.models import AT_MOST, DAY, MONTH, WEEK, Activity, Goal, Record

ONE_DAY = datetime.timedelta(days=1)


def date_range(first_date, last_date):
    date = first_date
    while date <= last_date:
        yield date
        date += ONE_DAY


def period_bounds(period, date):
    """The first and last day of the day, week (Monday to Sunday) or month the date is in."""
    if period == WEEK:
        first_date = date - datetime.timedelta(days=date.weekday())
        return first_date, first_date + datetime.timedelta(days=6)
    if period == MONTH:
        first_date = date.replace(day=1)
        next_month = (first_date + datetime.timedelta(days=32)).replace(day=1)
        return first_date, next_month - ONE_DAY
    return date, date


@dataclasses.dataclass
class Progress:
    """The running total of a week or month against a weekly or monthly goal."""

    goal: Goal
    first_date: datetime.date
    last_date: datetime.date
    total: Decimal

    @property
    def is_met(self):
        return self.goal.is_met(self.total)

    @property
    def percent(self):
        if not self.goal.target:
            return 100
        return min(int(self.total * 100 / self.goal.target), 100)


class Journal:
    """One user's goals and records for some activities, around the days from first_date to last_date.

    With the Mr. Paralympia challenge the user plays, its exercises count by its points on its days instead of by
    the user's goals: one daily minimum for all of them together.
    """

    def __init__(self, user, activities, first_date, last_date, today, challenge=None):
        self.user = user
        self.activities = activities
        self.today = today
        self.challenge = challenge
        # The points count every exercise of the challenge, also the ones the player hid.
        self.paralympia_exercises = list(Activity.objects.filter(paralympia_points__isnull=False)) if challenge else []
        # Weekly and monthly goals look at whole weeks and months, so the records cover them too.
        first_date = min(period_bounds(WEEK, first_date)[0], period_bounds(MONTH, first_date)[0])
        last_date = min(max(period_bounds(WEEK, last_date)[1], period_bounds(MONTH, last_date)[1]), today)
        activity_ids = {activity.id for activity in [*activities, *self.paralympia_exercises]}
        records = Record.objects \
            .filter(user=user, activity__in=activity_ids, date__range=(first_date, last_date)) \
            .values_list('activity_id', 'date', 'value')
        self.values = {(activity_id, date): value for activity_id, date, value in records}
        self.logged_dates = {date for (_activity_id, date), value in self.values.items() if value}
        self.activity_id_2_goals = collections.defaultdict(list)  # newest first
        for goal in Goal.objects.filter(user=user, activity__in=activities).select_related('activity'):
            self.activity_id_2_goals[goal.activity_id].append(goal)

    def value(self, activity, date):
        return self.values.get((activity.id, date), Decimal(0))

    def goal_on(self, activity, date):
        """The user's goal valid on the date, else the activity's default; None when there is no goal."""
        goals = self.activity_id_2_goals[activity.id]
        goal = next((goal for goal in goals if goal.valid_from <= date), activity.default_goal)
        return goal if goal.direction else None

    def goal_for(self, activity, date):
        """The goal that judges the date: a daily goal day by day, a weekly or monthly one as at the end of the
        week or month (today for the current one), so changing it judges the whole week or month by the new goal."""
        if self.follows_paralympia(activity, date):
            return None
        goal = self.goal_on(activity, date)
        if goal is not None and goal.period != DAY:
            goal = self.goal_on(activity, min(period_bounds(goal.period, date)[1], self.today))
        return goal

    def has_daily_goal(self, activity, date):
        goal = self.goal_for(activity, date)
        return goal is not None and goal.period == DAY

    def day_state(self, activity, date):
        """ok, part (some, not enough), over (a daily limit), logged (without a daily goal) or '' (nothing)."""
        value = self.value(activity, date)
        goal = self.goal_for(activity, date)
        if goal is None or goal.period != DAY:
            return 'logged' if value else ''
        if goal.direction == AT_MOST:
            if value > goal.target:
                return 'over'
            # Nothing logged at all is not a day within the limits, only a day without records.
            return 'ok' if date in self.logged_dates else ''
        if value >= goal.target:
            return 'ok'
        return 'part' if value else ''

    def progress(self, activity, date):
        """The week or month around the date against a weekly or monthly goal; None for other goals."""
        goal = self.goal_for(activity, date)
        if goal is None or goal.period == DAY:
            return None
        first_date, last_date = period_bounds(goal.period, date)
        days = date_range(first_date, min(last_date, self.today))
        total = sum((self.value(activity, day) for day in days), Decimal(0))
        return Progress(goal=goal, first_date=first_date, last_date=last_date, total=total)

    def is_paralympia_day(self, date):
        return self.challenge is not None and self.challenge.includes(date)

    def follows_paralympia(self, activity, date):
        return activity.paralympia_points is not None and self.is_paralympia_day(date)

    @property
    def paralympia_activities(self):
        """The challenge's exercises the user sees; paralympia_points counts the hidden ones too."""
        return [activity for activity in self.activities if activity.paralympia_points is not None]

    def paralympia_points(self, date):
        return sum(
            (activity.paralympia_points_for(self.value(activity, date)) for activity in self.paralympia_exercises),
            Decimal(0),
        )

    def paralympia_state(self, date):
        """ok (the minimum is there), part (some points) or '' (none), like a daily goal."""
        points = self.paralympia_points(date)
        if points >= self.challenge.minimum_points(date):
            return 'ok'
        return 'part' if points else ''

    def last_dates(self, date):
        """When each activity was last done, on the date or before."""
        return dict(
            Record.objects
            .filter(user=self.user, activity__in=self.activities, value__gt=0, date__lte=date)
            .values('activity')
            .annotate(last_date=Max('date'))
            .values_list('activity', 'last_date')
        )


def is_judged(state, date, today):
    """Today counts once its goal is met; until then it is still on."""
    return date < today or state == 'ok'

