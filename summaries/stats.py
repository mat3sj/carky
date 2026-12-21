"""How a month, quarter or year went, for its summary email: computed from records and goals like the overview.

Daily goals count on the days with a record, like the categories of the overview; Mr. Paralympia's minimum counts as
one daily goal on the days of its challenge.
"""
import calendar
import collections
import datetime
from decimal import ROUND_FLOOR, Decimal

from django.db.models import Q, Sum
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

from gym.history import History
from gym.models import TIME, WEIGHT, Set, kg
from habits.amounts import format_amount, plain
from habits.models import AT_LEAST, AT_MOST, DAY, MONTH, WEEK, Activity, Challenge, Record
from habits.progress import ONE_DAY, Journal, date_range, period_bounds

QUARTER = 'quarter'
YEAR = 'year'
# The biggest first: when more are due on one day, only the biggest one goes.
KINDS = [YEAR, QUARTER, MONTH]
KM_PER_MARATHON = Decimal('42.195')
TONNES_PER_ELEPHANT = 6
# A daily goal met on fewer days than this over a quarter gets a smaller goal suggested.
SUGGEST_BELOW = Decimal('0.7')


def bounds(kind, date):
    """The first and last day of the month, quarter or year the date is in."""
    if kind == MONTH:
        return period_bounds(MONTH, date)
    if kind == QUARTER:
        first_date = date.replace(month=3 * ((date.month - 1) // 3) + 1, day=1)
        last_month = first_date.month + 2
        return first_date, first_date.replace(month=last_month, day=calendar.monthrange(date.year, last_month)[1])
    return date.replace(month=1, day=1), date.replace(month=12, day=31)


def previous_bounds(kind, date):
    """The month, quarter or year before the one the date is in."""
    return bounds(kind, bounds(kind, date)[0] - ONE_DAY)


def level(met, judged):
    """How dark a day is in a calendar: 0 nothing logged, 1 something, 2 most daily goals met, 3 all of them."""
    if judged is None:
        return 0
    if not judged or met < judged * .6:
        return 1
    return 3 if met == judged else 2


def change(current, previous, is_limit=False):
    """The change against the period before: (text, 'better' | 'worse' | 'same')."""
    if not previous:
        return (_('new'), 'worse' if is_limit else 'better') if current else ('–', 'same')
    percent = int((current - previous) * 100 / previous)
    if percent == 0:
        return '= 0 %', 'same'
    is_better = (percent > 0) != is_limit
    return f'{"▲" if percent > 0 else "▼"} {abs(percent)} %', 'better' if is_better else 'worse'


def set_measure_text(workout_set):
    """What a lift's progress is measured in: the estimated one-rep max, reps or seconds."""
    if workout_set.exercise.kind == WEIGHT:
        return kg(workout_set.measure)
    if workout_set.exercise.kind == TIME:
        return f'{workout_set.measure} s'
    return ngettext('%(count)s rep', '%(count)s reps', workout_set.measure) % {'count': workout_set.measure}


class Summary:
    def __init__(self, user, kind, date):
        """The summary of the month, quarter or year the date is in."""
        self.user = user
        self.kind = kind
        self.first_date, self.last_date = bounds(kind, date)
        self.previous_first_date, self.previous_last_date = previous_bounds(kind, date)
        self.days = list(date_range(self.first_date, self.last_date))
        self.challenge = Challenge.of(user)
        period_records = Q(
            records__user=user,
            records__date__range=(self.first_date, self.last_date),
            records__value__gt=0,
        )
        self.activities = list(Activity.objects.filter(Q(trackers=user) | period_records).distinct())
        # From the period before, to compare with it.
        self.journal = Journal(
            user, self.activities, self.previous_first_date, self.last_date, self.last_date, self.challenge,
        )
        self.logged_days = [date for date in self.days if date in self.journal.logged_dates]
        self.date_2_daily_goals = {}
        self.activity_id_2_previous_total = dict(
            Record.objects
            .filter(user=user, date__range=(self.previous_first_date, self.previous_last_date))
            .values('activity')
            .annotate(total=Sum('value'))
            .values_list('activity', 'total')
        )

    @property
    def is_empty(self):
        return not self.logged_days

    # Days

    def daily_goals(self, date):
        """(met, judged) daily goals on a day with a record, Mr. Paralympia's minimum as one; None without one."""
        if date not in self.date_2_daily_goals:
            self.date_2_daily_goals[date] = self.judge_daily_goals(date)
        return self.date_2_daily_goals[date]

    def judge_daily_goals(self, date):
        journal = self.journal
        if date not in journal.logged_dates:
            return None
        states = [
            journal.day_state(activity, date)
            for activity in self.activities
            if journal.has_daily_goal(activity, date)
        ]
        if journal.is_paralympia_day(date) and journal.paralympia_exercises:
            states.append(journal.paralympia_state(date))
        return states.count('ok'), len(states)

    def percent(self, first_date=None, last_date=None):
        """The share of daily goals met, on the days with a record; None without a goal to judge."""
        met = judged = 0
        for date in date_range(first_date or self.first_date, last_date or self.last_date):
            goals = self.daily_goals(date)
            if goals:
                met += goals[0]
                judged += goals[1]
        return int(met * 100 / judged) if judged else None

    @property
    def previous_percent(self):
        return self.percent(self.previous_first_date, self.previous_last_date)

    @property
    def percent_change(self):
        """Percentage points more (or fewer, below zero) than in the period before; None when either has none."""
        if self.percent() is None or self.previous_percent is None:
            return None
        return self.percent() - self.previous_percent

    def level(self, date):
        goals = self.daily_goals(date)
        return level(*goals) if goals else 0

    @property
    def longest_streak(self):
        """(days, first date, last date) of the longest run of days with a record, or None."""
        best = None
        run_first = None
        for date in self.days:
            if date in self.journal.logged_dates:
                run_first = run_first or date
                length = (date - run_first).days + 1
                if best is None or length > best[0]:
                    best = (length, run_first, date)
            else:
                run_first = None
        return best

    @property
    def best_day(self):
        """The day with the most of its daily goals met: {date, met, judged}, or None."""
        candidates = []
        for date in self.logged_days:
            met, judged = self.daily_goals(date)
            if judged:
                candidates.append((met / judged, met, date, judged))
        if not candidates:
            return None
        _share, met, date, judged = max(candidates, key=lambda candidate: candidate[:2])
        return {'date': date, 'met': met, 'judged': judged}

    def calendar_weeks(self):
        """The month's days, a list a week (Monday first), None for the days around it; each day {date, level}."""
        cells = [None] * self.first_date.weekday()
        cells += [{'date': date, 'level': self.level(date)} for date in self.days]
        cells += [None] * (-len(cells) % 7)
        return [cells[index:index + 7] for index in range(0, len(cells), 7)]

    def year_months(self):
        """A row a month, a cell for each of 31 days: {label, days: [level or None]}."""
        months = []
        for month in range(1, 13):
            first_date = self.first_date.replace(month=month)
            length = calendar.monthrange(first_date.year, month)[1]
            levels = [self.level(first_date.replace(day=day)) for day in range(1, length + 1)]
            months.append({'date': first_date, 'levels': levels + [None] * (31 - length)})
        return months

    # Activities

    def total(self, activity, first_date=None, last_date=None):
        return sum(
            (self.journal.value(activity, date) for date in date_range(first_date or self.first_date,
                                                                       last_date or self.last_date)),
            Decimal(0),
        )

    def days_done(self, activity):
        return sum(1 for date in self.days if self.journal.value(activity, date))

    def is_limit(self, activity):
        goal = self.journal.goal_on(activity, self.last_date)
        return goal is not None and goal.direction == AT_MOST

    def goal_result(self, activity):
        """How its goal went: days met, weeks or months met, or the times over a limit."""
        journal = self.journal
        if journal.follows_paralympia(activity, self.last_date):
            return _('Mr. Paralympia points')
        goal = journal.goal_for(activity, self.last_date)
        if goal is None:
            return _('no goal')
        if goal.period == DAY:
            states = [journal.day_state(activity, date) for date in self.days]
            if goal.direction == AT_MOST:
                over = states.count('over')
                if not over:
                    return _('within the limit')
                return ngettext('over the limit once', 'over the limit %(count)s×', over) % {'count': over}
            total = len(self.days)
            return ngettext('%(met)s/%(total)s day', '%(met)s/%(total)s days', total) % {
                'met': states.count('ok'), 'total': total,
            }
        last_dates = [
            date for date in self.days
            if date == period_bounds(goal.period, date)[1]
        ]
        progresses = [journal.progress(activity, date) for date in last_dates]
        progresses = [progress for progress in progresses if progress is not None]
        if not progresses:
            return str(goal)
        met = sum(progress.is_met for progress in progresses)
        total = len(progresses)
        if goal.period == WEEK:
            return ngettext('%(met)s/%(total)s week', '%(met)s/%(total)s weeks', total) % {'met': met, 'total': total}
        return ngettext('%(met)s/%(total)s month', '%(met)s/%(total)s months', total) % {'met': met, 'total': total}

    @property
    def rows(self):
        """The activities done in the period (and the tracked ones with a goal), in the order of the overview."""
        categories = [category for category, _label in Activity.CATEGORY_CHOICES]
        rows = []
        for activity in sorted(self.activities, key=lambda activity: (categories.index(activity.category),
                                                                      activity.order, activity.name)):
            total = self.total(activity)
            has_goal = self.journal.goal_for(activity, self.last_date) is not None
            if not total and not (has_goal and activity.trackers.filter(pk=self.user.pk).exists()):
                continue
            days_done = self.days_done(activity)
            trend, trend_kind = change(
                total, self.activity_id_2_previous_total.get(activity.id, Decimal(0)), self.is_limit(activity),
            )
            average = None
            if not activity.is_yes_no and days_done > 1:
                average = format_amount((total / days_done).quantize(Decimal('0.1')), activity)
            rows.append({
                'activity': activity,
                'total': format_amount(total, activity),
                'average': average,
                'trend': trend,
                'trend_kind': trend_kind,
                'goal': self.goal_result(activity),
                'days_done': days_done,
            })
        return rows

    # Mr. Paralympia and the gym

    @property
    def paralympia(self):
        """{days, met, points, top}: the challenge's days in the period, minimums met, points and the exercise that
        brought most of them; None without them."""
        journal = self.journal
        days = [date for date in self.days if journal.is_paralympia_day(date)]
        if not days or not journal.paralympia_exercises:
            return None
        points = sum((journal.paralympia_points(date) for date in days), Decimal(0))
        exercise_points = {
            exercise: sum((exercise.paralympia_points_for(journal.value(exercise, date)) for date in days), Decimal(0))
            for exercise in journal.paralympia_exercises
        }
        top = max(exercise_points, key=exercise_points.get)
        return {
            'days': len(days),
            'met': sum(journal.paralympia_state(date) == 'ok' for date in days),
            'points': plain(points.to_integral_value(rounding=ROUND_FLOOR)),
            'top': top if exercise_points[top] else None,
        }

    def sets(self, first_date=None, last_date=None):
        return list(
            Set.objects
            .filter(workout__user=self.user, workout__date__range=(first_date or self.first_date,
                                                                   last_date or self.last_date))
            .select_related('workout', 'exercise')
            .order_by('workout__date', 'position')
        )

    @property
    def gym(self):
        """{workouts, tonnes, elephants, records: [{exercise, set}]}: the period's workouts and new personal bests,
        better than every set before the period; None without a workout."""
        sets = self.sets()
        if not sets:
            return None
        history = History(self.user, before=self.first_date)
        exercise_2_best = {}
        for workout_set in sets:
            best = exercise_2_best.get(workout_set.exercise)
            if best is None or workout_set.measure > best.measure:
                exercise_2_best[workout_set.exercise] = workout_set
        records = []
        for exercise, best in exercise_2_best.items():
            before = history.best(exercise)
            if before is not None and best.measure > before.measure:
                records.append({'exercise': exercise, 'set': best, 'measure': set_measure_text(best)})
        tonnes = sum((workout_set.volume for workout_set in sets), Decimal(0)) / 1000
        return {
            'workouts': len({workout_set.workout_id for workout_set in sets}),
            'tonnes': plain(tonnes.quantize(Decimal(1))),
            'elephants': int(tonnes / TONNES_PER_ELEPHANT),
            'records': records[:3],
            'strongest': max(
                (workout_set for workout_set in sets if workout_set.exercise.kind == WEIGHT),
                key=lambda workout_set: workout_set.estimated_max,
                default=None,
            ),
        }

    # A quarter

    def month_bounds(self):
        first_date = self.first_date
        while first_date <= self.last_date:
            yield period_bounds(MONTH, first_date)
            first_date = period_bounds(MONTH, first_date)[1] + ONE_DAY

    @property
    def months(self):
        """{date, percent, height} a month, height for a bar of at most 100 px."""
        months = [{'date': first_date, 'percent': self.percent(first_date, last_date)}
                  for first_date, last_date in self.month_bounds()]
        for month in months:
            month['height'] = max(month['percent'] or 0, 4)
        return months

    @property
    def changes(self):
        """{better: [...], worse: [...]}: the biggest changes from the first month to the last one."""
        months = list(self.month_bounds())
        (first_from, first_to), (last_from, last_to) = months[0], months[-1]
        better, worse = [], []
        for activity in self.activities:
            before, after = self.total(activity, first_from, first_to), self.total(activity, last_from, last_to)
            if not before or before == after:
                continue
            percent = (after - before) * 100 / before
            item = {
                'activity': activity,
                'before': format_amount(before, activity),
                'after': format_amount(after, activity),
                'size': abs(percent),
            }
            if (percent > 0) != self.is_limit(activity):
                better.append(item)
            else:
                worse.append(item)
        return {
            'better': sorted(better, key=lambda item: -item['size'])[:3],
            'worse': sorted(worse, key=lambda item: -item['size'])[:2],
        }

    def week_bars(self, activity, mondays):
        totals = []
        for monday in mondays:
            sunday = monday + datetime.timedelta(days=6)
            first_date, last_date = max(monday, self.first_date), min(sunday, self.last_date)
            totals.append((self.total(activity, first_date, last_date), first_date, last_date))
        highest = max(total for total, _first, _last in totals) or 1
        bars = []
        for total, first_date, last_date in totals:
            bars.append({'height': max(int(total * 32 / highest), 2), 'is_met': self.is_week_met(activity, first_date,
                                                                                                    last_date)})
        return bars

    def is_week_met(self, activity, first_date, last_date):
        """A weekly goal met, or a daily one on most of the week's days; None for other goals."""
        goal = self.journal.goal_for(activity, last_date)
        if goal is None or goal.period == MONTH:
            return None
        if goal.period == WEEK:
            progress = self.journal.progress(activity, last_date)
            return progress.is_met if progress else None
        days = list(date_range(first_date, last_date))
        return sum(self.journal.day_state(activity, date) == 'ok' for date in days) * 2 > len(days)

    @property
    def weeks(self):
        """The four activities done on most days, a bar a week: {activity, bars, met, judged}."""
        mondays = list(date_range(period_bounds(WEEK, self.first_date)[0], self.last_date))[::7]
        rows = []
        for activity in sorted(self.activities, key=self.days_done, reverse=True)[:4]:
            if not self.days_done(activity):
                break
            bars = self.week_bars(activity, mondays)
            judged = [bar['is_met'] for bar in bars if bar['is_met'] is not None]
            rows.append({'activity': activity, 'bars': bars, 'met': sum(judged), 'judged': len(judged)})
        return rows

    @property
    def lifts(self):
        """The three exercises with the most sets: their first and best measure in the period."""
        exercise_2_sets = collections.defaultdict(list)
        for workout_set in self.sets():
            exercise_2_sets[workout_set.exercise].append(workout_set)
        lifts = []
        for exercise, sets in sorted(exercise_2_sets.items(), key=lambda item: -len(item[1]))[:3]:
            first_workout = [workout_set for workout_set in sets if workout_set.workout_id == sets[0].workout_id]
            first = max(first_workout, key=lambda workout_set: workout_set.measure)
            best = max(sets, key=lambda workout_set: workout_set.measure)
            if best.workout_id != first.workout_id:
                lifts.append({'exercise': exercise, 'first': set_measure_text(first), 'best': set_measure_text(best)})
        return lifts

    @property
    def suggestion(self):
        """A smaller goal for the daily minimum met least often, between 10 and 70 % of the days: {activity, percent,
        target, smaller}, or None."""
        candidates = []
        for activity in self.activities:
            goal = self.journal.goal_on(activity, self.last_date)
            if goal is None or goal.direction != AT_LEAST or goal.period != DAY or activity.is_yes_no:
                continue
            if self.journal.follows_paralympia(activity, self.last_date):
                continue
            met = sum(self.journal.day_state(activity, date) == 'ok' for date in self.days)
            share = Decimal(met) / len(self.days)
            smaller = (goal.target * Decimal('0.75') / activity.step).to_integral_value(ROUND_FLOOR) * activity.step
            if Decimal('0.1') <= share < SUGGEST_BELOW and 0 < smaller < goal.target:
                candidates.append((share, activity, goal.target, smaller))
        if not candidates:
            return None
        share, activity, target, smaller = min(candidates, key=lambda candidate: candidate[0])
        return {
            'activity': activity,
            'percent': int(share * 100),
            'target': format_amount(target, activity),
            'smaller': format_amount(smaller, activity),
        }

    # A year

    @property
    def tally_count(self):
        """Every record of the year: one tally mark each."""
        return Record.objects \
            .filter(user=self.user, date__range=(self.first_date, self.last_date), value__gt=0) \
            .count()

    @property
    def top_activities(self):
        """The three activities done on most days, limits left out (nobody brags about coffee): {activity, total,
        days, marathons}."""
        top = []
        activities = [activity for activity in self.activities if not self.is_limit(activity)]
        for activity in sorted(activities, key=self.days_done, reverse=True)[:3]:
            days_done = self.days_done(activity)
            if not days_done:
                break
            total = self.total(activity)
            top.append({
                'activity': activity,
                'total': format_amount(total, activity),
                'days': days_done,
                'marathons': plain((total / KM_PER_MARATHON).quantize(Decimal('0.1')))
                if activity.unit == 'km' and total >= KM_PER_MARATHON else None,
            })
        return top

    @property
    def best_month(self):
        """{date, percent} of the month with the most daily goals met, or None."""
        months = [month for month in self.months if month['percent'] is not None]
        return max(months, key=lambda month: month['percent'], default=None)
