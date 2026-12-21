import datetime
from decimal import Decimal
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Max, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _

from gym.models import Workout
from habits.amounts import format_amount, plain, short_amount
from habits.export import CONTENT_TYPE, export_workbook
from habits.forms import ActivityForm, ActivityNameForm, DayForm, GoalForm
from habits.models import AT_LEAST, AT_MOST, DAY, MONTH, WEEK, Activity, Challenge, Record
from habits.progress import ONE_DAY, Journal, date_range, is_judged, period_bounds

NEW_ACTIVITY_DAYS = 14


@login_required
def home(request):
    return redirect('day')


def parse_date(date_text, today):
    """A date from the URL, never later than today; 404 for anything else."""
    if not date_text:
        return today
    try:
        return min(datetime.date.fromisoformat(date_text), today)
    except ValueError:
        raise Http404


def tracked_activities(user, challenge, date=None):
    """What the user tracks. A Mr. Paralympia player tracks all its exercises but the ones they hid, as its minimum
    adds them all up; a hidden one still shows on the date when it has a record then (logged in Mr. Paralympia)."""
    activities = Activity.objects.filter(trackers=user)
    if challenge is not None:
        hidden_ids = set(user.hidden_activities.values_list('id', flat=True))
        if date is not None:
            hidden_ids -= set(
                Record.objects
                .filter(user=user, activity__in=hidden_ids, date=date, value__gt=0)
                .values_list('activity_id', flat=True)
            )
        activities = Activity.objects \
            .filter(Q(trackers=user) | Q(paralympia_points__isnull=False)) \
            .exclude(id__in=hidden_ids) \
            .distinct()
    return list(activities)


def by_category(activities):
    """[(category label, [activities])] in the order of Activity.CATEGORY_CHOICES, empty categories left out."""
    return [
        (label, [activity for activity in activities if activity.category == category])
        for category, label in Activity.CATEGORY_CHOICES
        if any(activity.category == category for activity in activities)
    ]


def checklist(journal, date):
    """Weekly and monthly goals around the date, grouped by when they end: what's missing, and what's done."""
    activity_id_2_last_date = journal.last_dates(date)
    groups = {}
    done = []
    for activity in journal.activities:
        progress = journal.progress(activity, date)
        if progress is None or progress.goal.direction != AT_LEAST:
            continue
        if progress.is_met:
            done.append(activity)
            continue
        group = groups.setdefault(progress.last_date, {
            'period': progress.goal.period,
            'last_date': progress.last_date,
            'days_left': (progress.last_date - journal.today).days + 1,
            'items': [],
        })
        group['items'].append({
            'activity': activity,
            'progress': progress,
            'last_date': activity_id_2_last_date.get(activity.id),
        })
    return {'groups': sorted(groups.values(), key=lambda group: group['last_date']), 'done': done}


def gym_summary(user, date):
    """What the gym activity shows on "my day" instead of a tick: the day's workout and a link to it."""
    workout = Workout.objects \
        .filter(user=user, date=date) \
        .annotate(set_count=Count('sets'), exercise_count=Count('sets__exercise', distinct=True)) \
        .first()
    return {
        'url': reverse('gym_workout', args=[date.isoformat()]),
        'set_count': workout.set_count if workout else 0,
        'exercise_count': workout.exercise_count if workout else 0,
    }


def day_row(journal, form, activity, date):
    goal = journal.goal_for(activity, date)
    progress = journal.progress(activity, date)
    state = journal.day_state(activity, date)
    if goal is None:
        ring = 'none'
    elif progress:
        ring = 'ok' if progress.is_met else 'over' if goal.direction == AT_MOST else ''
    else:
        ring = state if state in ('ok', 'over') else ''
    return {
        'activity': activity,
        'field': form.field_for(activity),
        'goal': goal,
        'points': activity.paralympia_points if journal.follows_paralympia(activity, date) else None,
        'gym': gym_summary(journal.user, date) if activity.is_gym_log else None,
        'state': state,
        'progress': progress,
        'ring': ring,
        'percent': progress.percent if progress else daily_percent(journal.value(activity, date), goal),
    }


def day_context(journal, form, date):
    """The day's activities in sections by category; on Mr. Paralympia's days its exercises get a section first."""
    today = journal.today
    paralympia_activities = journal.paralympia_activities if journal.is_paralympia_day(date) else []
    sections = []
    if paralympia_activities:
        points = journal.paralympia_points(date)
        minimum = journal.challenge.minimum_points(date)
        sections.append({
            'label': 'Mr. Paralympia',
            'rows': [day_row(journal, form, activity, date) for activity in paralympia_activities],
            'paralympia': {
                'day_number': journal.challenge.day_number(date),
                'points': points,
                'minimum': minimum,
                'state': journal.paralympia_state(date),
                'percent': min(int(points * 100 / minimum), 100) if minimum else 100,
                'is_locked': journal.challenge.is_locked(date, today),
            },
        })
    other_activities = [activity for activity in journal.activities if activity not in paralympia_activities]
    for label, activities in by_category(other_activities):
        sections.append({'label': label, 'rows': [day_row(journal, form, activity, date) for activity in activities]})
    rows = [row for section in sections for row in section['rows']]
    daily_states = [row['state'] for row in rows if row['goal'] and row['goal'].period == DAY]
    if paralympia_activities:
        daily_states.append(sections[0]['paralympia']['state'])
    met_count = daily_states.count('ok')
    return {
        'date': date,
        'today': today,
        'yesterday': today - ONE_DAY,
        'previous_date': date - ONE_DAY,
        'next_date': date + ONE_DAY if date < today else None,
        'form': form,
        'sections': sections,
        'daily_count': len(daily_states),
        'met_count': met_count,
        'missing_count': len(daily_states) - met_count,
        'met_percent': int(met_count * 100 / len(daily_states)) if daily_states else 100,
        'checklist': checklist(journal, date),
        'is_yesterday_empty': date == today and (today - ONE_DAY) not in journal.logged_dates,
    }


def daily_percent(value, goal):
    """How full the ring of a daily minimum is; limits and activities without a goal have none."""
    if goal is None or goal.period != DAY or goal.direction != AT_LEAST or not goal.target:
        return 0
    return min(int(value * 100 / goal.target), 100)


@login_required
def day(request, date_text=''):
    today = timezone.localdate()
    date = parse_date(date_text, today)
    challenge = Challenge.of(request.user)
    activities = tracked_activities(request.user, challenge, date)
    # The autosave on "my day" asks for the panel back instead of a redirect.
    is_autosave = request.headers.get('X-Autosave') == '1'
    form = DayForm(
        request.POST or None,
        user=request.user,
        activities=activities,
        date=date,
        is_paralympia_locked=challenge is not None and challenge.is_locked(date, today),
    )
    if request.method == 'POST' and form.is_valid():
        form.save()
        if not is_autosave:
            return redirect('day', date_text=date.isoformat())
    # From the day before, to tell whether yesterday is empty.
    journal = Journal(request.user, activities, date - ONE_DAY, date, today, challenge)
    template = 'habits/_day_panel.html' if is_autosave else 'habits/day.html'
    return render(request, template, day_context(journal, form, date))


def overview_cells(journal, activity, days, is_week):
    cells = []
    for date in days:
        if date > journal.today:
            cells.append({'date': date, 'state': 'future'})
            continue
        value = journal.value(activity, date)
        cells.append({
            'date': date,
            'state': journal.day_state(activity, date),
            'text': short_amount(value, activity) if is_week and value else '',
            'title': f'{activity.name}: {format_amount(value, activity)}',
        })
    return cells


def overview_summary(journal, activity, days):
    """The last column: days met for a daily goal, the latest week or month for others, else the sum."""
    last_date = min(days[-1], journal.today)
    goal = journal.goal_for(activity, last_date)
    if goal is not None and goal.period == DAY:
        states = [(date, journal.day_state(activity, date)) for date in days if date <= journal.today]
        judged = [state for date, state in states if is_judged(state, date, journal.today)]
        met = judged.count('ok')
        return {'text': f'{met}/{len(judged)}', 'state': 'ok' if judged and met == len(judged) else ''}
    if goal is not None:
        progress = journal.progress(activity, last_date)
        text = f'{format_amount(progress.total, activity)} / {format_amount(progress.goal.target, activity)}'
        return {'text': text, 'state': 'ok' if progress.is_met else 'over' if goal.direction != AT_LEAST else ''}
    total = sum((journal.value(activity, date) for date in days if date <= journal.today), Decimal(0))
    return {'text': format_amount(total, activity) if total else '–', 'state': ''}


def category_cells(journal, activities, days, is_paralympia=False):
    """The share of daily goals met in a category, for every day something was logged. Mr. Paralympia's minimum is
    one daily goal of its exercises, and its days show the points."""
    cells = []
    for date in days:
        judged = [
            journal.day_state(activity, date)
            for activity in activities
            if journal.has_daily_goal(activity, date)
        ]
        has_points = is_paralympia and journal.is_paralympia_day(date)
        if has_points:
            judged.append(journal.paralympia_state(date))
        if date > journal.today or date not in journal.logged_dates or not judged:
            cells.append({'date': date, 'state': 'future' if date > journal.today else '', 'percent': None})
            continue
        share = judged.count('ok') / len(judged)
        state = 'ok' if share == 1 else 'part' if share >= .6 else 'low'
        if has_points and len(judged) == 1:
            state = judged[0]
        percent = int(share * 100)
        text = plain(journal.paralympia_points(date)) if has_points else percent
        cells.append({'date': date, 'state': state, 'percent': percent, 'text': text})
    return cells


def overview_category(journal, label, activities, days, is_week, is_paralympia=False):
    cells = category_cells(journal, activities, days, is_paralympia)
    percents = [cell['percent'] for cell in cells if cell['percent'] is not None]
    return {
        'label': label,
        'cells': cells,
        'average': int(sum(percents) / len(percents)) if percents else None,
        'rows': [
            {
                'activity': activity,
                'cells': overview_cells(journal, activity, days, is_week),
                'summary': overview_summary(journal, activity, days),
            }
            for activity in activities
        ],
    }


def render_overview(request, owner, is_own):
    today = timezone.localdate()
    period = MONTH if request.GET.get('period') == MONTH else WEEK
    date = parse_date(request.GET.get('date', ''), today)
    first_date, last_date = period_bounds(period, date)
    days = list(date_range(first_date, last_date))
    challenge = Challenge.of(owner)
    activities = tracked_activities(owner, challenge)
    journal = Journal(owner, activities, first_date, last_date, today, challenge)
    is_week = period == WEEK
    categories = []
    paralympia_activities = []
    if any(journal.is_paralympia_day(date) for date in days):
        paralympia_activities = journal.paralympia_activities
        categories.append(overview_category(journal, 'Mr. Paralympia', paralympia_activities, days, is_week, True))
    other_activities = [activity for activity in activities if activity not in paralympia_activities]
    for label, category_activities in by_category(other_activities):
        categories.append(overview_category(journal, label, category_activities, days, is_week))
    only_categories = request.GET.get('categories') == '1'

    def url(**changes):
        query = {'period': period, 'date': date.isoformat(), 'categories': int(only_categories)} | changes
        return f'{request.path}?{urlencode(query)}'

    return render(request, 'habits/overview.html', {
        'owner': owner,
        'is_own': is_own,
        'period': period,
        'days': days,
        'today': today,
        'first_date': first_date,
        'last_date': last_date,
        'categories': categories,
        'only_categories': only_categories,
        'week_url': url(period=WEEK),
        'month_url': url(period=MONTH),
        'activities_url': url(categories=0),
        'categories_url': url(categories=1),
        'previous_url': url(date=(first_date - ONE_DAY).isoformat()),
        'next_url': url(date=(last_date + ONE_DAY).isoformat()) if last_date < today else None,
    })


@login_required
def overview(request):
    return render_overview(request, request.user, is_own=True)


@staff_member_required
def user_overview(request, user_id):
    """The admin sees anyone's overview, read only; records are fixed in Django admin."""
    owner = get_object_or_404(get_user_model(), pk=user_id)
    return render_overview(request, owner, is_own=owner == request.user)


def activities_context(user, journal, bound_activity=None, bound_form=None, activity_form=None):
    """bound_form is a goal or name form of bound_activity that didn't validate, shown open with its errors."""
    tracked_ids = {activity.id for activity in tracked_activities(user, journal.challenge)}
    is_new_after = timezone.now() - datetime.timedelta(days=NEW_ACTIVITY_DAYS)
    rows = []
    for activity in journal.activities:
        current_goal = journal.goal_on(activity, journal.today)
        is_goal_open = activity == bound_activity and isinstance(bound_form, GoalForm)
        is_name_open = activity == bound_activity and isinstance(bound_form, ActivityNameForm)
        if is_goal_open:
            goal_form = bound_form
        else:
            goal_form = GoalForm(prefix=f'goal-{activity.id}', initial={
                'direction': current_goal.direction if current_goal else '',
                'target': current_goal.target if current_goal else None,
                'period': current_goal.period if current_goal else DAY,
            })
        rows.append({
            'activity': activity,
            'is_tracked': activity.id in tracked_ids,
            # A player switches off an exercise of Mr. Paralympia by hiding it: the sync would switch it on again.
            'is_paralympia': journal.challenge is not None and activity.paralympia_points is not None,
            'is_new': activity.created_at > is_new_after and activity.created_by_id not in (None, user.id),
            'goal': current_goal,
            'goal_form': goal_form,
            'is_goal_open': is_goal_open,
            'name_form': bound_form if is_name_open else (
                ActivityNameForm(instance=activity, user=user, prefix=f'name-{activity.id}')
                if activity.can_be_renamed_by(user) else None
            ),
            'is_name_open': is_name_open,
            'history': journal.activity_id_2_goals[activity.id],
        })
    return {
        'categories': [
            (label, [row for row in rows if row['activity'] in activities])
            for label, activities in by_category(journal.activities)
        ],
        'activity_form': activity_form or ActivityForm(user=user),
        'is_activity_form_open': activity_form is not None,
    }


@login_required
def activities(request):
    user = request.user
    today = timezone.localdate()
    # Every activity they can see, also the ones switched off: their goals stay for when they are switched on again.
    journal = Journal(user, list(Activity.objects.visible_to(user)), today, today, today, Challenge.of(user))
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'add':
            form = ActivityForm(request.POST, user=user)
            if form.is_valid():
                activity = form.save(commit=False)
                activity.created_by = user
                activity.save()
                activity.trackers.add(user)
                messages.success(request, _('%(name)s added and switched on. Set its goal below.') % {
                    'name': activity.name,
                })
                return redirect(f'{reverse("activities")}#activity-{activity.id}')
            return render(request, 'habits/activities.html', activities_context(user, journal, activity_form=form))
        activity = get_object_or_404(Activity.objects.visible_to(user), pk=request.POST.get('activity'))
        if action == 'track':
            is_paralympia = journal.challenge is not None and activity.paralympia_points is not None
            if activity.id in {tracked.id for tracked in tracked_activities(user, journal.challenge)}:
                activity.trackers.remove(user)
                if is_paralympia:
                    activity.hidden_by.add(user)
                    messages.success(request, _(
                        '%(name)s hidden. What you log in Mr. Paralympia still counts towards your points.'
                    ) % {'name': activity.name})
            else:
                activity.trackers.add(user)
                activity.hidden_by.remove(user)
        elif action == 'goal':
            form = GoalForm(request.POST, prefix=f'goal-{activity.id}')
            if not form.is_valid():
                return render(request, 'habits/activities.html', activities_context(
                    user, journal, bound_activity=activity, bound_form=form,
                ))
            form.save(user, activity, journal)
            messages.success(request, _('Goal for %(name)s saved, valid from today.') % {'name': activity.name})
        elif action == 'rename':
            if not activity.can_be_renamed_by(user):
                raise PermissionDenied
            form = ActivityNameForm(request.POST, instance=activity, user=user, prefix=f'name-{activity.id}')
            if not form.is_valid():
                return render(request, 'habits/activities.html', activities_context(
                    user, journal, bound_activity=activity, bound_form=form,
                ))
            activity = form.save()
            messages.success(request, _('Renamed to %(name)s.') % {'name': activity.name})
        return redirect(f'{reverse("activities")}#activity-{activity.id}')
    return render(request, 'habits/activities.html', activities_context(user, journal))


@login_required
def export(request):
    """Everything the user logged, to download as an Excel workbook."""
    response = HttpResponse(export_workbook(request.user), content_type=CONTENT_TYPE)
    filename = f'carky-{timezone.localdate().isoformat()}.xlsx'
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


@staff_member_required
def usage(request):
    """How many people use the app and how often: days with a record, counted by the record's date."""
    today = timezone.localdate()
    first_date = today - datetime.timedelta(days=29)
    users = get_user_model().objects \
        .filter(Q(is_approved=True) | Q(is_staff=True), is_active=True) \
        .annotate(
            tracked_count=Count('tracked_activities', distinct=True),
            logged_days=Count(
                'records__date',
                filter=Q(records__value__gt=0, records__date__range=(first_date, today)),
                distinct=True,
            ),
            last_date=Max('records__date', filter=Q(records__value__gt=0, records__date__lte=today)),
        ) \
        .order_by('-last_date', 'email')
    user_counts = Record.objects \
        .filter(value__gt=0, date__range=(first_date, today)) \
        .values('date') \
        .annotate(users=Count('user', distinct=True))
    date_2_user_count = {row['date']: row['users'] for row in user_counts}
    week_ago = today - datetime.timedelta(days=6)
    active_last_week = Record.objects \
        .filter(value__gt=0, date__range=(week_ago, today)) \
        .values('user') \
        .distinct() \
        .count()
    daily_users = [{'date': date, 'count': date_2_user_count.get(date, 0)} for date in date_range(first_date, today)]
    most_users = max([day['count'] for day in daily_users] + [1])
    return render(request, 'habits/usage.html', {
        'users': users,
        'user_count': len(users),
        'waiting': get_user_model().objects.waiting_for_approval(),
        'active_today': date_2_user_count.get(today, 0),
        'active_last_week': active_last_week,
        'daily_users': [{**day, 'percent': int(day['count'] * 100 / most_users)} for day in daily_users],
        'user_activities': Activity.objects
            .filter(created_by__isnull=False)
            .select_related('created_by')
            .annotate(tracker_count=Count('trackers'))
            .order_by('-created_at')[:20],
    })
