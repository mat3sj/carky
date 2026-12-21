"""The summary emails: what they say, and sending the ones that are due, each once.

The worker (sync_paralympia --forever) calls send_due_summaries every hour. A summary is due from SEND_HOUR on the
first day after its month, quarter or year, and for a week after it, so a worker that was down catches up.
"""
import datetime
import logging
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import signing
from django.core.mail import EmailMultiAlternatives
from django.db.models import Q
from django.template.defaultfilters import capfirst
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import formats, timezone, translation
from django.utils.dateformat import format as format_date
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

from habits.models import MONTH
from summaries.models import SentSummary
from summaries.stats import KINDS, QUARTER, YEAR, Summary, previous_bounds

logger = logging.getLogger(__name__)

SEND_HOUR = 7
MONDAY = datetime.date(2024, 1, 1)  # any Monday, to name the days of a week
CATCH_UP_DAYS = 7
KIND_2_FIELD = {
    MONTH: 'gets_monthly_summary',
    QUARTER: 'gets_quarterly_summary',
    YEAR: 'gets_yearly_summary',
}
UNSUBSCRIBE_SALT = 'summaries.unsubscribe'
LEVEL_COLORS = ['#eceeed', '#cdebd9', '#7cc39d', '#1f7a4a']
LEVEL_TEXT_COLORS = ['#5f6662', '#1d1c1d', '#1d1c1d', '#ffffff']
# A week's bar: its goal met, not met, or no weekly or daily goal to judge it by.
BAR_COLORS = {True: '#1f7a4a', False: '#cdebd9', None: '#9fb3a9'}


def number(value):
    return formats.number_format(value, force_grouping=True)


def days_text(count):
    return ngettext('%(count)s day', '%(count)s days', count) % {'count': number(count)}


def unsubscribe_token(user, kind):
    return signing.dumps([user.pk, kind], salt=UNSUBSCRIBE_SALT)


def read_unsubscribe_token(token):
    """(user, kind), or None for a token that isn't ours."""
    try:
        user_id, kind = signing.loads(token, salt=UNSUBSCRIBE_SALT)
    except (signing.BadSignature, ValueError, TypeError):
        return None
    user = get_user_model().objects.filter(pk=user_id).first()
    return (user, kind) if user and kind in KIND_2_FIELD else None


def period_label(summary):
    if summary.kind == MONTH:
        return capfirst(format_date(summary.first_date, 'F Y'))
    if summary.kind == QUARTER:
        return _('Q%(number)s %(year)s') % {
            'number': (summary.first_date.month + 2) // 3, 'year': summary.first_date.year,
        }
    return str(summary.first_date.year)


def subject(summary, period):
    if summary.kind == MONTH:
        count = len(summary.logged_days)
        return ngettext(
            '%(period)s in Čárky: %(count)s day with a record',
            '%(period)s in Čárky: %(count)s days with a record',
            count,
        ) % {'period': period, 'count': count}
    if summary.kind == QUARTER:
        return _('%(period)s in Čárky') % {'period': period}
    return _('Your year %(period)s in Čárky') % {'period': period}


def comparison(summary):
    """▲ 9 percentage points compared with last month, or None."""
    points = summary.percent_change
    if points is None:
        return None
    if points == 0:
        return {MONTH: _('the same as last month'), QUARTER: _('the same as last quarter'),
                YEAR: _('the same as last year')}[summary.kind]
    against = {MONTH: _('compared with last month'), QUARTER: _('compared with last quarter'),
               YEAR: _('compared with last year')}[summary.kind]
    amount = ngettext('%(count)s percentage point', '%(count)s percentage points', abs(points)) % {
        'count': abs(points),
    }
    return f'{"▲" if points > 0 else "▼"} {amount} {against}'


def best_day_text(best_day):
    if best_day is None:
        return None
    met, judged = best_day['met'], best_day['judged']
    if met == judged:
        goals = ngettext('the only daily goal met', 'all %(count)s daily goals met', judged) % {'count': judged}
    else:
        goals = ngettext('%(met)s of %(count)s daily goal met', '%(met)s of %(count)s daily goals met', judged) % {
            'met': met, 'count': judged,
        }
    return {'date': capfirst(format_date(best_day['date'], 'l j. n.')), 'goals': goals}


def streak_text(streak):
    length, first_date, last_date = streak
    if length == 1:
        return days_text(1)
    return f'{days_text(length)} ({format_date(first_date, "j. n.")}–{format_date(last_date, "j. n.")})'


def paralympia_text(paralympia):
    if paralympia is None:
        return None
    text = ngettext(
        '%(points)s points, the minimum met on %(met)s of %(days)s day.',
        '%(points)s points, the minimum met on %(met)s of %(days)s days.',
        paralympia['days'],
    ) % {'points': number(paralympia['points']), 'met': paralympia['met'], 'days': paralympia['days']}
    if paralympia['top']:
        text += ' ' + _('Most of them came from %(name)s.') % {'name': paralympia['top'].name}
    return text


def gym_context(gym):
    if gym is None:
        return None
    context = {
        'workouts': ngettext('%(count)s workout', '%(count)s workouts', gym['workouts']) % {'count': gym['workouts']},
        'records': [
            {'exercise': record['exercise'].name, 'set': record['set'].text, 'measure': record['measure']}
            for record in gym['records']
        ],
        'lifted': None,
        'strongest': None,
    }
    if gym['tonnes']:
        context['lifted'] = _('%(tonnes)s t lifted') % {'tonnes': number(gym['tonnes'])}
        if gym['elephants']:
            context['lifted'] += ', ' + ngettext(
                'about one elephant', 'about %(count)s elephants', gym['elephants'],
            ) % {'count': gym['elephants']}
    if gym['strongest']:
        context['strongest'] = f'{gym["strongest"].exercise.name} {gym["strongest"].text}'
    return context


def url(name, *args, **query):
    return settings.SITE_URL + reverse(name, args=args) + (f'?{urlencode(query)}' if query else '')


def tiles(summary):
    if summary.kind == YEAR:
        year_tiles = []
        for top in summary.top_activities:
            note = days_text(top['days'])
            if top['marathons']:
                note += ', ' + _('%(count)s marathons') % {'count': number(top['marathons'])}
            year_tiles.append({'value': top['total'], 'label': top['activity'].name, 'note': note})
        if summary.percent() is not None:
            best_month = summary.best_month
            year_tiles.append({
                'value': f'{summary.percent()} %',
                'label': _('of daily goals met'),
                'note': _('best: %(month)s') % {'month': format_date(best_month['date'], 'F')} if best_month else '',
            })
        return year_tiles
    streak = summary.longest_streak
    month_tiles = [
        {'value': number(len(summary.logged_days)), 'label': ngettext(
            'day with a record', 'days with a record', len(summary.logged_days))},
    ]
    if summary.percent() is not None:
        month_tiles.append({'value': f'{summary.percent()} %', 'label': _('of daily goals met')})
    if streak:
        month_tiles.append({'value': days_text(streak[0]), 'label': _('longest streak')})
    return month_tiles


def context(summary):
    """Everything a summary email shows, in the active language."""
    user = summary.user
    period = period_label(summary)
    total_days = len(summary.days)
    logged = len(summary.logged_days)
    context = {
        'summary': summary,
        'kind': summary.kind,
        'period': period,
        'subject': subject(summary, period),
        'eyebrow': {
            MONTH: _('Monthly summary'), QUARTER: _('Quarterly summary'), YEAR: _('The year in tally marks'),
        }[summary.kind],
        'heading': ngettext(
            '%(count)s day of %(total)s with a record',
            '%(count)s days of %(total)s with a record',
            logged,
        ) % {'count': logged, 'total': total_days},
        'percent': summary.percent(),
        'comparison': comparison(summary),
        'tiles': tiles(summary),
        'rows': summary.rows,
        'best_day': best_day_text(summary.best_day),
        'paralympia': paralympia_text(summary.paralympia),
        'gym': gym_context(summary.gym),
        'level_colors': LEVEL_COLORS,
        'weekdays': [format_date(MONDAY + datetime.timedelta(days=day), 'D') for day in range(7)],
        'trend_hint': {
            MONTH: _('The arrow compares with last month; on the right, how the goal went.'),
            QUARTER: _('The arrow compares with last quarter; on the right, how the goal went.'),
            YEAR: _('The arrow compares with last year; on the right, how the goal went.'),
        }[summary.kind],
        'overview_url': url('overview', period=MONTH, date=summary.last_date.isoformat()),
        'activities_url': url('activities'),
        'profile_url': url('profile'),
        'export_url': url('export'),
        'unsubscribe_url': url('summary_unsubscribe', unsubscribe_token(user, summary.kind)),
        'schedule': {
            MONTH: _('The monthly summary comes on the first day of a month.'),
            QUARTER: _('The quarterly summary comes on the first day of January, April, July and October.'),
            YEAR: _('The yearly summary comes on the first of January.'),
        }[summary.kind],
    }
    if summary.kind == MONTH:
        context['weeks'] = [
            [
                {'day': cell['date'].day, 'color': LEVEL_COLORS[cell['level']],
                 'text_color': LEVEL_TEXT_COLORS[cell['level']]} if cell else None
                for cell in week
            ]
            for week in summary.calendar_weeks()
        ]
    if summary.kind == QUARTER:
        best_month = summary.best_month
        context['months'] = [
            {'label': format_date(month['date'], 'F'),
             'percent': f'{month["percent"]} %' if month['percent'] is not None else '–',
             'height': month['height'], 'color': LEVEL_COLORS[3 if month == best_month else 2]}
            for month in summary.months
        ]
        context['changes'] = summary.changes
        context['week_rows'] = [
            {
                'name': row['activity'].name,
                'bars': [{'height': bar['height'], 'color': BAR_COLORS[bar['is_met']]} for bar in row['bars']],
                'note': ngettext('%(met)s of %(count)s week', '%(met)s of %(count)s weeks', row['judged']) % {
                    'met': row['met'], 'count': row['judged'],
                } if row['judged'] else '',
            }
            for row in summary.weeks
        ]
        context['lifts'] = summary.lifts
        suggestion = summary.suggestion
        if suggestion:
            context['suggestion'] = _(
                '%(name)s: the daily goal met on %(percent)s %% of the days. How about %(smaller)s instead of '
                '%(target)s? A smaller goal you meet counts for more than a big one you don’t.'
            ) % {**suggestion, 'name': suggestion['activity'].name}
            context['suggestion_url'] = url('activities') + f'#activity-{suggestion["activity"].id}'
    if summary.kind == YEAR:
        tally_count = summary.tally_count
        context['heading'] = ngettext('%(count)s tally mark', '%(count)s tally marks', tally_count) % {
            'count': number(tally_count),
        }
        context['lead'] = ngettext(
            'on %(count)s day with a record. Every record is one tally mark.',
            'on %(count)s days with a record. Every record is one tally mark.',
            logged,
        ) % {'count': number(logged)}
        context['months'] = [
            {'label': format_date(month['date'], 'M'),
             'colors': [LEVEL_COLORS[level] if level is not None else None for level in month['levels']]}
            for month in summary.year_months()
        ]
        facts = []
        streak = summary.longest_streak
        if streak:
            facts.append((_('Longest streak'), streak_text(streak)))
        best_month = summary.best_month
        if best_month:
            facts.append((_('Best month'), _('%(month)s, %(percent)s %% of daily goals') % {
                'month': format_date(best_month['date'], 'F'), 'percent': best_month['percent'],
            }))
        if summary.top_activities:
            top = summary.top_activities[0]
            facts.append((_('Most faithful'), f'{top["activity"].name}, {days_text(top["days"])}'))
        gym = context['gym']
        if gym:
            facts.append((_('Gym'), gym['workouts'] + (f', {gym["lifted"]}' if gym['lifted'] else '')))
            if gym['strongest']:
                facts.append((_('Heaviest lift'), gym['strongest']))
        context['facts'] = facts
    return context


def render(summary):
    """(subject, text, html) in the user's language."""
    with translation.override(summary.user.language):
        email_context = context(summary)
        text = render_to_string('summaries/summary.txt', email_context).strip()
        html = render_to_string('summaries/summary.html', email_context)
        return email_context['subject'], text, html, email_context['unsubscribe_url']


def send_summary(summary, to=None):
    subject_line, text, html, unsubscribe_url = render(summary)
    message = EmailMultiAlternatives(subject_line, text, to=[to or summary.user.email], headers={
        'List-Unsubscribe': f'<{unsubscribe_url}>',
        'List-Unsubscribe-Post': 'List-Unsubscribe=One-Click',
    })
    message.attach_alternative(html, 'text/html')
    message.send()


def due_periods(today):
    """[(kind, a date in the period)] of the months, quarters and years that ended at most a week ago, the biggest
    first."""
    due = []
    for kind in KINDS:
        first_date, last_date = previous_bounds(kind, today)
        if (today - last_date).days <= CATCH_UP_DAYS:
            due.append((kind, first_date, last_date))
    return due


def send_due_summaries(now=None):
    """Sends every user the summaries they want that are due and not sent yet. Of those covering the same days (all
    three on New Year's Day) only the biggest goes. A summary with nothing logged is skipped."""
    now = timezone.localtime(now)
    if now.hour < SEND_HOUR:
        return
    due = due_periods(now.date())
    users = get_user_model().objects \
        .filter(Q(is_approved=True) | Q(is_staff=True), is_active=True)
    for user in users:
        handled = set(user.sent_summaries.values_list('kind', 'first_date'))
        sent_last_date = None
        for kind, first_date, last_date in due:
            if not getattr(user, KIND_2_FIELD[kind]) or (kind, first_date) in handled:
                continue
            if sent_last_date == last_date:
                SentSummary.objects.create(user=user, kind=kind, first_date=first_date, is_skipped=True)
                continue
            try:
                summary = Summary(user, kind, first_date)
                if summary.is_empty:
                    SentSummary.objects.create(user=user, kind=kind, first_date=first_date, is_skipped=True)
                    continue
                send_summary(summary)
            except Exception:
                # Tried again in an hour; the others still go.
                logger.exception('Sending the %s summary to %s failed', kind, user.email)
                continue
            SentSummary.objects.create(user=user, kind=kind, first_date=first_date)
            sent_last_date = last_date
            logger.info('Sent the %s summary from %s to %s', kind, first_date, user.email)
