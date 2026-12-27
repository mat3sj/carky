"""Two-way sync of exercises with Mr. Paralympia over its /api/sync/, run by `manage.py sync_paralympia`.

Users are paired by email. Each cell (user, exercise, date) is merged three ways with Record.synced_value, the value
both apps agreed on last time: a change on one side goes to the other one, and when both sides changed, Mr. Paralympia
wins. Mr. Paralympia takes changes only for days it hasn't locked yet; older changes stay in Čárky.
"""
import datetime
import json
import logging
import urllib.request
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db.models import Q
from django.db.models.functions import Lower

from habits.models import Activity, Challenge, Record

logger = logging.getLogger(__name__)

PULL = 'pull'
PUSH = 'push'
# Mr. Paralympia's units as Čárky shows them; repetitions have none.
PARALYMPIA_UNIT_2_UNIT = {'km': 'km', 'm': 'm', 's': 's', 'min': 'min'}


def call_api(method, query='', payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(
        f'{settings.PARALYMPIA_URL.rstrip("/")}/api/sync/{query}',
        data=data,
        method=method,
        headers={
            'Authorization': f'Bearer {settings.PARALYMPIA_SYNC_TOKEN}',
            'Content-Type': 'application/json',
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def merge(local, remote, synced):
    """PULL the remote value, PUSH the local one, or None when both sides agree."""
    if local == remote:
        return None
    synced = synced if synced is not None else Decimal(0)
    if remote == synced:
        return PUSH
    return PULL  # only Mr. Paralympia changed, or both did and Mr. Paralympia wins


def approve_paralympia_users(approved_emails):
    """Whoever an admin approved in Mr. Paralympia doesn't wait in Čárky."""
    for user in get_user_model().objects.waiting_for_approval():
        if user.email.lower() in approved_emails:
            user.approve()
            logger.info('Approved %s, approved in Mr. Paralympia', user.email)


def mark_players(player_emails):
    """Flags who plays Mr. Paralympia now; only their approved, active accounts sync."""
    users = get_user_model().objects.annotate(email_lower=Lower('email'))
    users.filter(email_lower__in=player_emails).exclude(is_paralympia_player=True).update(is_paralympia_player=True)
    users.exclude(email_lower__in=player_emails).exclude(is_paralympia_player=False).update(is_paralympia_player=False)
    players = users \
        .filter(Q(is_approved=True) | Q(is_staff=True), email_lower__in=player_emails, is_active=True)
    return {user.email.lower(): user for user in players}


def track_challenge_exercises(players):
    """Players have the challenge's exercises switched on: from the sync after they join it, and from the sync after it
    adds one. They stay on after the challenge, for the player to switch off. An exercise a player hid stays off."""
    Tracking = Activity.trackers.through
    Hiding = Activity.hidden_by.through
    exercise_ids = set(Activity.objects.filter(paralympia_points__isnull=False).values_list('id', flat=True))
    tracked_or_hidden = {
        pair
        for through in [Tracking, Hiding]
        for pair in through.objects
        .filter(user__in=players, activity_id__in=exercise_ids)
        .values_list('user_id', 'activity_id')
    }
    Tracking.objects.bulk_create([
        Tracking(user_id=player.id, activity_id=exercise_id)
        for player in players
        for exercise_id in exercise_ids
        if (player.id, exercise_id) not in tracked_or_hidden
    ])


def parse_date(text):
    return datetime.date.fromisoformat(text) if text else None


def save_rules(rules):
    """Keeps the challenge and its exercises' units and points, which its players log by."""
    key_2_exercise = {exercise['key']: exercise for exercise in rules['exercises']} if rules else {}
    for activity in Activity.objects.exclude(paralympia_key=''):
        exercise = key_2_exercise.get(activity.paralympia_key)
        points = Decimal(exercise['points_per_unit']) if exercise else None
        unit = PARALYMPIA_UNIT_2_UNIT.get(exercise['unit'], '') if exercise else activity.unit
        whole_points = bool(exercise.get('whole_points')) if exercise else False
        exercise_rules = (points, unit, whole_points)
        if (activity.paralympia_points, activity.unit, activity.paralympia_whole_points) != exercise_rules:
            activity.paralympia_points = points
            activity.unit = unit
            activity.paralympia_whole_points = whole_points
            activity.save(update_fields=['paralympia_points', 'unit', 'paralympia_whole_points'])
    if rules is None:
        Challenge.objects.all().delete()
        return None
    challenge, _created = Challenge.objects.update_or_create(pk=1, defaults={
        'start_date': parse_date(rules['start_date']),
        'end_date': parse_date(rules['end_date']),
        'open_from': parse_date(rules['open_from']),
        'edit_days': rules['edit_days'],
        'first_day_minimum': rules['first_day_minimum'],
        'minimum_increment': rules['minimum_increment'],
    })
    return challenge


def sync(all_days=False):
    """Every minute the days Mr. Paralympia still takes changes for, with all_days the whole current challenge.

    The open days can reach into the warm-up before the start, but the whole challenge starts on its start date: the
    days before it can belong to an older challenge, which the API no longer lists, so their records would look
    deleted in Mr. Paralympia.
    """
    state = call_api('GET', '')
    approve_paralympia_users(set(state['approved_emails']))
    email_2_user = mark_players(set(state['players']))
    challenge = save_rules(state['challenge'])
    if challenge is None or not email_2_user:
        return
    track_challenge_exercises(list(email_2_user.values()))
    open_from = challenge.open_from
    first_date = challenge.start_date if all_days else open_from
    if first_date is None:
        return
    if all_days:
        state = call_api('GET', f'?from={first_date.isoformat()}')
    key_2_activity = {activity.paralympia_key: activity for activity in Activity.objects.exclude(paralympia_key='')}

    remote = {}
    for entry in state['entries']:
        user = email_2_user.get(entry['email'])
        activity = key_2_activity.get(entry['exercise'])
        if user and activity:
            remote[user, activity, parse_date(entry['date'])] = Decimal(entry['amount'])
    local = {
        (record.user, record.activity, record.date): record
        for record in Record.objects
        .filter(user__in=email_2_user.values(), activity__in=key_2_activity.values(), date__gte=first_date)
        .select_related('user', 'activity')
    }

    pushes = []
    for cell in local.keys() | remote.keys():
        user, activity, date = cell
        record = local.get(cell)
        local_value = record.value if record else Decimal(0)
        remote_value = remote.get(cell, Decimal(0))
        action = merge(local_value, remote_value, record.synced_value if record else None)
        if action == PULL:
            Record.objects.update_or_create(
                user=user,
                activity=activity,
                date=date,
                defaults={'value': remote_value, 'synced_value': remote_value},
            )
        elif action == PUSH and open_from and date >= open_from:
            pushes.append((record, local_value))
        elif action is None and record and record.synced_value != local_value:
            Record.objects.filter(pk=record.pk).update(synced_value=local_value)

    if pushes:
        results = call_api('POST', payload={'entries': [
            {
                'email': record.user.email.lower(),
                'exercise': record.activity.paralympia_key,
                'date': record.date.isoformat(),
                'amount': str(value),
            }
            for record, value in pushes
        ]})['results']
        for (record, value), result in zip(pushes, results):
            if result == 'saved':
                Record.objects.filter(pk=record.pk).update(synced_value=value)
            else:
                logger.warning('Mr. Paralympia refused %s (%s)', record, result)
