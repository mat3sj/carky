import datetime
import io
from decimal import Decimal
from unittest import mock

from allauth.account.models import EmailAddress
from django.core import mail
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone, translation
from openpyxl import load_workbook

from accounts.models import User
from gym.models import Exercise, Set, Workout
from habits import paralympia
from habits.forms import ActivityForm, DayForm, GoalForm
from habits.models import AT_LEAST, AT_MOST, DAY, WEEK, Activity, Challenge, Goal, Record
from habits.paralympia import PULL, PUSH, merge
from habits.progress import ONE_DAY, Journal

TODAY = datetime.date(2027, 3, 17)  # a Wednesday
MONDAY = datetime.date(2027, 3, 15)


def create_user(email='anna@example.cz', **kwargs):
    return User.objects.create_user(email=email, password='secret-password', is_approved=True, **kwargs)


def create_activity(name, **kwargs):
    return Activity.objects.create(category='sport', name_cs=name, **kwargs)


def record(user, activity, date, value, **kwargs):
    return Record.objects.create(user=user, activity=activity, date=date, value=Decimal(value), **kwargs)


class GoalsTests(TestCase):
    def setUp(self):
        self.user = create_user()
        self.pushups = create_activity('Kliky X', goal_direction=AT_LEAST, goal_target=50)
        self.coffee = create_activity('Káva X', goal_direction=AT_MOST, goal_target=2)
        self.bathroom = create_activity(
            'Koupelna X', is_yes_no=True, goal_direction=AT_LEAST, goal_target=1, goal_period=WEEK,
        )
        self.activities = [self.pushups, self.coffee, self.bathroom]

    def journal(self, first_date=MONDAY, last_date=TODAY):
        return Journal(self.user, self.activities, first_date, last_date, TODAY)

    def test_daily_minimum(self):
        record(self.user, self.pushups, MONDAY, 50)
        record(self.user, self.pushups, TODAY - ONE_DAY, 20)
        journal = self.journal()

        self.assertEqual(journal.day_state(self.pushups, MONDAY), 'ok')
        self.assertEqual(journal.day_state(self.pushups, TODAY - ONE_DAY), 'part')
        self.assertEqual(journal.day_state(self.pushups, TODAY), '')

    def test_a_limit_is_kept_only_on_days_with_a_record(self):
        record(self.user, self.pushups, MONDAY, 10)  # coffee not logged, but the day was
        record(self.user, self.coffee, TODAY - ONE_DAY, 3)
        journal = self.journal()

        self.assertEqual(journal.day_state(self.coffee, MONDAY), 'ok')
        self.assertEqual(journal.day_state(self.coffee, TODAY - ONE_DAY), 'over')
        self.assertEqual(journal.day_state(self.coffee, TODAY), '')

    def test_days_keep_the_goal_they_had(self):
        Goal.objects.create(user=self.user, activity=self.pushups, valid_from=TODAY, direction=AT_LEAST, target=30)
        record(self.user, self.pushups, MONDAY, 40)
        record(self.user, self.pushups, TODAY, 40)
        journal = self.journal()

        self.assertEqual(journal.day_state(self.pushups, MONDAY), 'part')
        self.assertEqual(journal.day_state(self.pushups, TODAY), 'ok')

    def test_weekly_goal_counts_the_week_by_the_goal_at_its_end(self):
        record(self.user, self.bathroom, MONDAY, 1)
        Goal.objects.create(
            user=self.user, activity=self.bathroom, valid_from=TODAY, direction=AT_LEAST, target=2, period=WEEK,
        )
        journal = self.journal()

        progress = journal.progress(self.bathroom, MONDAY)
        self.assertEqual((progress.total, progress.goal.target, progress.is_met), (1, 2, False))
        self.assertEqual(journal.day_state(self.bathroom, MONDAY), 'logged')
        self.assertFalse(journal.has_daily_goal(self.bathroom, MONDAY))

    def test_no_goal(self):
        Goal.objects.create(user=self.user, activity=self.pushups, valid_from=MONDAY, direction='')
        record(self.user, self.pushups, TODAY, 5)
        journal = self.journal()

        self.assertIsNone(journal.goal_for(self.pushups, TODAY))
        self.assertEqual(journal.day_state(self.pushups, TODAY), 'logged')
        self.assertEqual(journal.goal_on(self.pushups, MONDAY - ONE_DAY).target, 50)

    def test_goal_form_starts_today_and_going_back_drops_the_change(self):
        def save(**data):
            form = GoalForm({f'goal-{key}': value for key, value in data.items()}, prefix='goal')
            self.assertTrue(form.is_valid(), form.errors)
            form.save(self.user, self.pushups, self.journal())

        save(direction=AT_LEAST, target='30', period=DAY)
        self.assertEqual(list(Goal.objects.values_list('valid_from', 'target')), [(TODAY, 30)])
        save(direction=AT_LEAST, target='50', period=DAY)  # yesterday's goal again
        self.assertFalse(Goal.objects.exists())
        save(direction='', target='12', period=WEEK)
        goal = Goal.objects.get()
        self.assertEqual((goal.direction, goal.target, goal.period), ('', None, DAY))

    def test_goal_form_needs_a_target(self):
        form = GoalForm({'goal-direction': AT_LEAST, 'goal-target': '', 'goal-period': DAY}, prefix='goal')
        self.assertFalse(form.is_valid())
        self.assertIn('target', form.errors)

    def test_goal_text(self):
        with translation.override('en'):
            self.assertEqual(str(self.coffee.default_goal), 'at most 2 a day')
            self.assertEqual(str(Goal(activity=self.coffee, direction=AT_MOST, target=0)), 'none at all')
            self.assertEqual(str(self.bathroom.default_goal), 'at least 1× a week')
        with translation.override('cs'):
            self.assertEqual(str(self.bathroom.default_goal), 'alespoň 1× za týden')
            self.assertEqual(str(Goal(activity=self.coffee, direction=AT_LEAST, target='2.5')), 'alespoň 2,5 za den')


class FormsTests(TestCase):
    def setUp(self):
        self.user = create_user()
        self.pushups = create_activity('Kliky X')
        self.dishes = create_activity('Nádobí X', is_yes_no=True)

    def save_day(self, activity_2_value):
        form = DayForm(
            {f'activity-{activity.id}': value for activity, value in activity_2_value.items()},
            user=self.user, activities=[self.pushups, self.dishes], date=TODAY,
        )
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        return sorted(Record.objects.values_list('value', flat=True))

    def test_two_saves_of_a_day_at_once(self):
        """The autosave and the beacon of a page being left can both find the day without a record."""
        first, second = [
            DayForm(
                {f'activity-{self.pushups.id}': value},
                user=self.user, activities=[self.pushups, self.dishes], date=TODAY,
            )
            for value in ['20', '25']
        ]
        for form in [first, second]:
            self.assertTrue(form.is_valid(), form.errors)
            form.save()

        self.assertEqual(Record.objects.get().value, 25)

    def test_day_form_writes_only_changes_and_keeps_zeros(self):
        self.assertEqual(self.save_day({}), [])
        self.assertEqual(self.save_day({self.pushups: '12', self.dishes: 'on'}), [1, 12])
        # A zero stays, so the sync tells a deletion from nothing.
        self.assertEqual(self.save_day({self.pushups: '0'}), [0, 0])

    def test_day_form_takes_czech_decimals(self):
        with translation.override('cs'):
            self.assertEqual(self.save_day({self.pushups: '2,5'}), [Decimal('2.5')])

    def test_activity_form_refuses_a_name_that_exists(self):
        create_activity('Úklid garáže', name_en='Garage cleaning')
        for name_cs, name_en in [('uklid  GARAZE', ''), ('Garáž', 'garage cleaning')]:
            form = ActivityForm(
                {'name_cs': name_cs, 'name_en': name_en, 'category': 'home', 'step': '1'}, user=self.user,
            )
            self.assertFalse(form.is_valid())

    def test_private_activity_names_are_unique_per_author(self):
        boris = create_user('boris@example.cz')
        create_activity('Sauna', is_private=True, created_by=boris)
        data = {'name_cs': 'sauna', 'category': 'sport', 'step': '1', 'is_private': 'on'}

        form = ActivityForm(data, user=self.user)
        self.assertTrue(form.is_valid(), form.errors)
        form.instance.created_by = self.user
        form.save()
        # Boris's own and the shared one are both there for him, Anna's isn't.
        form = ActivityForm({**data, 'name_cs': 'Sauna', 'is_private': ''}, user=self.user)
        self.assertFalse(form.is_valid())
        form = ActivityForm({**data, 'name_cs': 'Sauna', 'is_private': ''}, user=boris)
        self.assertFalse(form.is_valid())

    def test_activity_form_tick_has_no_unit(self):
        form = ActivityForm({
            'name_cs': 'Zalít kytky', 'category': 'home', 'is_yes_no': 'on', 'unit': 'l', 'step': '5',
        }, user=self.user)
        self.assertTrue(form.is_valid(), form.errors)
        activity = form.save()
        self.assertEqual((activity.unit, activity.step), ('', 1))

    def test_english_name_falls_back_to_czech(self):
        activity = create_activity('Otužování X')
        with translation.override('en'):
            self.assertEqual(activity.name, 'Otužování X')
        activity.name_en = 'Cold water'
        with translation.override('en'):
            self.assertEqual(activity.name, 'Cold water')


@mock.patch('django.utils.timezone.localdate', lambda *args: TODAY)
class ViewsTests(TestCase):
    def setUp(self):
        self.anna = create_user()
        self.boris = create_user('boris@example.cz')
        self.pushups = Activity.objects.get(name_cs='Kliky')
        self.pushups.trackers.add(self.anna, self.boris)
        self.client.force_login(self.anna)

    def test_new_users_track_the_default_activities(self):
        self.assertEqual(
            set(create_user('cyril@example.cz').tracked_activities.values_list('name_cs', flat=True)),
            {'Spánek', 'Kroky', 'Voda', 'Sportovní aktivita', 'Čtení'},
        )

    def test_unapproved_user_waits(self):
        waiting = User.objects.create_user(email='new@example.cz', password='secret-password')
        self.client.force_login(waiting)
        self.assertRedirects(self.client.get(reverse('day')), reverse('waiting_for_approval'))

    def test_day_saves_and_autosave_answers_with_the_panel(self):
        url = reverse('day', args=[(TODAY - ONE_DAY).isoformat()])
        response = self.client.post(url, {f'activity-{self.pushups.id}': '60'}, headers={'X-Autosave': '1'})

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'habits/_day_panel.html')
        self.assertContains(response, 'id="day-ring-%d" class="ring ok"' % self.pushups.id)
        self.assertEqual(Record.objects.get(user=self.anna).value, 60)

    def test_day_redirects_after_a_plain_post_and_never_goes_past_today(self):
        response = self.client.post(reverse('day', args=['2099-01-01']), {f'activity-{self.pushups.id}': '5'})
        self.assertRedirects(response, reverse('day', args=[TODAY.isoformat()]))
        self.assertEqual(Record.objects.get().date, TODAY)
        self.assertEqual(self.client.get(reverse('day', args=['nonsense'])).status_code, 404)

    def test_pages_render(self):
        record(self.anna, self.pushups, TODAY, 10)
        for url in [
            reverse('day'),
            reverse('overview'),
            reverse('overview') + '?period=month&categories=1',
            reverse('activities'),
            reverse('profile'),
        ]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_everyone_sees_only_their_own_records(self):
        record(self.boris, self.pushups, TODAY, 77)
        self.assertNotContains(self.client.get(reverse('overview')), '77')
        self.assertNotContains(self.client.get(reverse('day')), '77')
        for url in [reverse('usage'), reverse('user_overview', args=[self.boris.id])]:
            self.assertEqual(self.client.get(url).status_code, 302)

    def test_admin_sees_usage_and_anyones_overview_read_only(self):
        admin = User.objects.create_superuser(email='admin@example.cz', password='secret-password')
        record(self.boris, self.pushups, TODAY, 77)
        self.client.force_login(admin)

        self.assertContains(self.client.get(reverse('usage')), 'boris@example.cz')
        response = self.client.get(reverse('user_overview', args=[self.boris.id]))
        self.assertContains(response, '77')
        self.assertNotContains(response, reverse('day', args=[TODAY.isoformat()]))

    def test_new_activity_is_on_for_its_author_only(self):
        response = self.client.post(reverse('activities'), {
            'action': 'add', 'name_cs': 'Žonglování', 'category': 'mind', 'unit': 'min', 'step': '5',
        })
        activity = Activity.objects.get(name_cs='Žonglování')
        self.assertRedirects(response, f'{reverse("activities")}#activity-{activity.id}')
        self.assertEqual(list(activity.trackers.all()), [self.anna])
        self.assertEqual(activity.created_by, self.anna)

    def test_private_activity_is_hidden_from_the_others(self):
        self.client.post(reverse('activities'), {
            'action': 'add', 'name_cs': 'Krmení rybiček', 'category': 'home', 'step': '1', 'is_private': 'on',
        })
        activity = Activity.objects.get(name_cs='Krmení rybiček')
        self.assertTrue(activity.is_private)
        self.assertContains(self.client.get(reverse('activities')), 'Krmení rybiček')

        self.client.force_login(self.boris)
        self.assertNotContains(self.client.get(reverse('activities')), 'Krmení rybiček')
        response = self.client.post(reverse('activities'), {'action': 'track', 'activity': activity.id})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(list(activity.trackers.all()), [self.anna])

    def test_the_author_renames_their_activity_while_nobody_else_uses_it(self):
        juggling = create_activity('Žonglování', created_by=self.anna)
        juggling.trackers.add(self.anna)
        url = reverse('activities')
        prefix = f'name-{juggling.id}'
        self.assertContains(self.client.get(url), f'name="{prefix}-name_cs"')

        response = self.client.post(url, {
            'action': 'rename', 'activity': juggling.id, f'{prefix}-name_cs': 'kliky', f'{prefix}-name_en': '',
        })
        self.assertContains(response, 'už existuje')
        juggling.refresh_from_db()
        self.assertEqual(juggling.name_cs, 'Žonglování')

        response = self.client.post(url, {
            'action': 'rename', 'activity': juggling.id,
            f'{prefix}-name_cs': 'Žonglování se třemi míčky', f'{prefix}-name_en': 'Juggling',
        })
        self.assertRedirects(response, f'{url}#activity-{juggling.id}')
        juggling.refresh_from_db()
        self.assertEqual((juggling.name_cs, juggling.name_en), ('Žonglování se třemi míčky', 'Juggling'))

        juggling.trackers.add(self.boris)
        self.assertNotContains(self.client.get(url), f'name="{prefix}-name_cs"')
        response = self.client.post(url, {'action': 'rename', 'activity': juggling.id, f'{prefix}-name_cs': 'X'})
        self.assertEqual(response.status_code, 403)
        # Nobody renames an activity they didn't add.
        self.assertNotContains(self.client.get(url), f'name="name-{self.pushups.id}-name_cs"')

    def test_switch_and_goal(self):
        url = reverse('activities')
        self.client.post(url, {'action': 'track', 'activity': self.pushups.id})
        self.assertFalse(self.anna.tracked_activities.filter(pk=self.pushups.pk).exists())
        self.client.post(url, {'action': 'track', 'activity': self.pushups.id})
        self.assertTrue(self.anna.tracked_activities.filter(pk=self.pushups.pk).exists())

        prefix = f'goal-{self.pushups.id}'
        self.client.post(url, {
            'action': 'goal', 'activity': self.pushups.id,
            f'{prefix}-direction': AT_LEAST, f'{prefix}-target': '4', f'{prefix}-period': WEEK,
        })
        goal = Goal.objects.get(user=self.anna)
        self.assertEqual((goal.valid_from, goal.target, goal.period), (TODAY, 4, WEEK))
        self.assertFalse(Goal.objects.filter(user=self.boris).exists())

    def test_checklist_shows_unmet_weekly_goals(self):
        bathroom = Activity.objects.get(name_cs='Úklid koupelny')
        bathroom.trackers.add(self.anna)
        checklist_item = f'class="check-item" for="id_activity-{bathroom.id}"'
        self.assertContains(self.client.get(reverse('day')), checklist_item)
        record(self.anna, bathroom, MONDAY, 1)
        self.assertNotContains(self.client.get(reverse('day')), checklist_item)


@mock.patch('django.utils.timezone.localdate', lambda *args: TODAY)
class ExportTests(TestCase):
    def setUp(self):
        self.anna = create_user()
        self.client.force_login(self.anna)

    def download(self):
        response = self.client.get(reverse('export'))
        self.assertEqual(response['Content-Disposition'], 'attachment; filename="carky-2027-03-17.xlsx"')
        workbook = load_workbook(io.BytesIO(response.content))
        return {sheet.title: [list(row) for row in sheet.iter_rows(values_only=True)] for sheet in workbook}

    def test_exports_everything_the_user_logged(self):
        pushups = Activity.objects.get(name_cs='Kliky')
        water = Activity.objects.get(name_cs='Voda')
        record(self.anna, pushups, MONDAY, 40)
        record(self.anna, water, MONDAY, '1.5')
        record(self.anna, pushups, TODAY, 25)
        record(self.anna, water, TODAY, 0)  # a zero kept for the sync is no record
        record(create_user('boris@example.cz'), pushups, TODAY, 99)
        Goal.objects.create(user=self.anna, activity=pushups, valid_from=MONDAY, direction=AT_LEAST, target=30)
        workout = Workout.objects.create(user=self.anna, date=TODAY, note='Těžké')
        Set.objects.create(workout=workout, exercise=Exercise.objects.get(name_cs='Bench press'), position=0,
                           weight=Decimal('62.5'), reps=8)

        sheets = self.download()

        self.assertEqual(list(sheets), ['Po dnech', 'Záznamy', 'Cíle', 'Posilovna'])
        monday = datetime.datetime.combine(MONDAY, datetime.time())
        today = datetime.datetime.combine(TODAY, datetime.time())
        self.assertEqual(sheets['Po dnech'], [
            ['Datum', 'Kliky', f'Voda ({water.unit})'],
            [monday, 40, 1.5],
            [today, 25, None],
        ])
        self.assertEqual(sheets['Záznamy'][1:], [
            [monday, 'Sport', 'Kliky', 40, None],
            [monday, 'Životní styl', 'Voda', 1.5, water.unit],
            [today, 'Sport', 'Kliky', 25, None],
        ])
        self.assertEqual(sheets['Cíle'][1:], [[monday, 'Kliky', 'alespoň 30 za den']])
        self.assertEqual(sheets['Posilovna'][1:], [[today, 'Bench press', 'Prsa', 62.5, 8, None, 'Těžké']])

    def test_an_empty_export_still_opens(self):
        self.assertEqual(list(self.download()), ['Po dnech', 'Záznamy', 'Cíle'])


class MergeTests(TestCase):
    def test_merge(self):
        cases = [
            # local, remote, synced → action
            ('5', '5', None, None),
            ('5', '0', None, PUSH),  # new in Čárky
            ('0', '5', None, PULL),  # new in Mr. Paralympia
            ('7', '5', '5', PUSH),  # changed in Čárky
            ('5', '7', '5', PULL),  # changed in Mr. Paralympia
            ('0', '5', '5', PUSH),  # deleted in Čárky
            ('5', '0', '5', PULL),  # deleted in Mr. Paralympia
            ('6', '7', '5', PULL),  # changed on both sides: Mr. Paralympia wins
        ]
        for local, remote, synced, action in cases:
            with self.subTest(local=local, remote=remote, synced=synced):
                synced = Decimal(synced) if synced is not None else None
                self.assertEqual(merge(Decimal(local), Decimal(remote), synced), action)


class SyncTests(TestCase):
    def setUp(self):
        self.anna = create_user()
        self.pushups = Activity.objects.get(paralympia_key='pushups')
        self.running = Activity.objects.get(paralympia_key='running')
        self.open_from = TODAY - datetime.timedelta(days=4)
        self.locked_day = self.open_from - ONE_DAY
        self.posted = []
        self.state = {
            'today': TODAY.isoformat(),
            'challenge': {
                'start_date': (TODAY - datetime.timedelta(days=30)).isoformat(),
                'end_date': None,
                'open_from': self.open_from.isoformat(),
                'edit_days': 4,
                'first_day_minimum': 10,
                'minimum_increment': 5,
                'exercises': [
                    {'key': 'pushups', 'unit': 'reps', 'points_per_unit': '1'},
                    {'key': 'running', 'unit': 'km', 'points_per_unit': '20'},
                ],
            },
            'approved_emails': ['anna@example.cz'],
            'players': ['anna@example.cz'],
            'entries': [],
        }

    def entry(self, activity, date, amount):
        return {'email': 'anna@example.cz', 'exercise': activity.paralympia_key, 'date': date.isoformat(),
                'amount': amount}

    def sync(self, results=None, all_days=False):
        def call_api(method, query='', payload=None):
            if method == 'GET':
                return self.state
            self.posted.extend(payload['entries'])
            return {'results': results or ['saved'] * len(payload['entries'])}

        with mock.patch('habits.paralympia.call_api', call_api):
            paralympia.sync(all_days=all_days)

    def values(self):
        return {
            (item.activity.paralympia_key, item.date): (item.value, item.synced_value)
            for item in Record.objects.select_related('activity')
        }

    def test_pulls_new_entries_and_marks_players(self):
        self.state['entries'] = [self.entry(self.running, TODAY, '5.5')]
        self.sync()
        self.assertEqual(self.values(), {('running', TODAY): (Decimal('5.5'), Decimal('5.5'))})
        self.anna.refresh_from_db()
        self.assertTrue(self.anna.is_paralympia_player)
        self.assertEqual(self.posted, [])

    def test_pushes_local_changes_on_open_days_only(self):
        record(self.anna, self.pushups, TODAY, 40)
        record(self.anna, self.pushups, self.locked_day, 30)
        self.sync()
        self.assertEqual(self.posted, [self.entry(self.pushups, TODAY, '40.00')])
        self.assertEqual(self.values()[('pushups', TODAY)], (40, 40))

        self.sync(all_days=True)
        self.assertEqual(len(self.posted), 1)
        self.assertEqual(self.values()[('pushups', self.locked_day)], (30, None))

    def test_refused_push_stays_unsynced(self):
        record(self.anna, self.pushups, TODAY, 40)
        self.sync(results=['locked'])
        self.assertEqual(self.values()[('pushups', TODAY)], (40, None))

    def test_paralympia_wins_when_both_sides_changed(self):
        record(self.anna, self.pushups, TODAY, 60, synced_value=40)
        self.state['entries'] = [self.entry(self.pushups, TODAY, '50')]
        self.sync()
        self.assertEqual(self.values()[('pushups', TODAY)], (50, 50))
        self.assertEqual(self.posted, [])

    def test_deletion_in_paralympia_is_pulled(self):
        record(self.anna, self.pushups, TODAY, 40, synced_value=40)
        self.sync()
        self.assertEqual(self.values()[('pushups', TODAY)], (0, 0))

    def test_older_challenges_are_left_alone(self):
        before_start = TODAY - datetime.timedelta(days=31)
        record(self.anna, self.pushups, before_start, 40, synced_value=40)
        self.sync(all_days=True)
        self.assertEqual(self.values()[('pushups', before_start)], (40, 40))

    def test_only_players_sync(self):
        record(self.anna, self.pushups, TODAY, 40)
        self.state['players'] = []
        self.sync()
        self.assertEqual(self.posted, [])
        self.anna.refresh_from_db()
        self.assertFalse(self.anna.is_paralympia_player)

    def test_keeps_the_rules_of_the_challenge(self):
        self.sync()
        challenge = Challenge.objects.get()
        self.assertEqual((challenge.minimum_points(challenge.start_date + ONE_DAY), challenge.edit_days), (15, 4))
        self.running.refresh_from_db()
        self.assertEqual((self.running.paralympia_points, self.running.unit), (20, 'km'))
        self.assertIsNone(Activity.objects.get(paralympia_key='squats').paralympia_points)

        self.state['challenge']['exercises'] += [
            {'key': 'dips', 'unit': 'reps', 'points_per_unit': '3'},
            {'key': 'plank', 'unit': 's', 'points_per_unit': '0.2'},
            {'key': 'bulgariansquats', 'unit': 'reps', 'points_per_unit': '2'},
            {'key': 'calfraises', 'unit': 'reps', 'points_per_unit': '0.5', 'whole_points': True},
        ]
        self.sync()
        units = {
            activity.paralympia_key: (activity.paralympia_points, activity.unit, activity.decimal_places)
            for activity in Activity.objects.filter(paralympia_key__in=['dips', 'plank', 'bulgariansquats'])
        }
        self.assertEqual(units, {'dips': (3, '', 0), 'plank': (Decimal('0.2'), 's', 0), 'bulgariansquats': (2, '', 0)})
        calf_raises = Activity.objects.get(paralympia_key='calfraises')
        self.assertTrue(calf_raises.paralympia_whole_points)
        self.assertEqual(
            [calf_raises.paralympia_points_for(Decimal(value)) for value in ['1', '3', '4']],
            [0, 1, 2],
        )
        self.assertEqual(Activity.objects.get(paralympia_key='plank').paralympia_points_for(Decimal(7)), Decimal('1.4'))

        self.state['challenge'] = None
        self.sync()
        self.assertFalse(Challenge.objects.exists())
        self.assertFalse(Activity.objects.filter(paralympia_points__isnull=False).exists())

    def test_syncs_stretching_cycling_and_swimming_both_ways(self):
        cases = [
            # (name, key, unit, points, decimal places, pulled, logged here, pushed)
            ('Protahování', 'stretching', 'min', '1', 0, '20', 15, '15.00'),
            ('Kolo', 'cycling', 'km', '5', 1, '12.5', Decimal('7.5'), '7.50'),
            ('Plavání', 'swimming', 'm', '0.1', 0, '1000', 750, '750.00'),
        ]
        yesterday = TODAY - ONE_DAY
        expected_posts, expected_values = [], {}
        for name, key, unit, points, _places, pulled, logged, pushed in cases:
            activity = Activity.objects.get(name_cs=name)
            self.assertEqual((activity.paralympia_key, activity.is_yes_no), (key, False))
            self.state['challenge']['exercises'].append({'key': key, 'unit': unit, 'points_per_unit': points})
            self.state['entries'].append(self.entry(activity, yesterday, pulled))
            record(self.anna, activity, TODAY, logged)
            expected_posts.append(self.entry(activity, TODAY, pushed))
            expected_values[key, TODAY] = (logged, logged)
            expected_values[key, yesterday] = (Decimal(pulled), Decimal(pulled))

        self.sync()

        for name, _key, unit, points, places, *_rest in cases:
            activity = Activity.objects.get(name_cs=name)
            rules = (activity.paralympia_points, activity.unit, activity.decimal_places)
            self.assertEqual(rules, (Decimal(points), unit, places))
        self.assertCountEqual(self.posted, expected_posts)
        self.assertEqual(self.values(), expected_values)

    def test_players_get_the_challenge_exercises_switched_on(self):
        squats = Activity.objects.get(paralympia_key='squats')
        self.anna.tracked_activities.clear()
        self.state['players'] = []
        self.sync()
        self.assertFalse(self.anna.tracked_activities.exists())

        self.state['players'] = ['anna@example.cz']
        self.sync()
        self.assertEqual(set(self.anna.tracked_activities.all()), {self.pushups, self.running})

        self.state['challenge']['exercises'].append({'key': 'squats', 'unit': 'reps', 'points_per_unit': '0.5'})
        self.sync()
        self.assertEqual(set(self.anna.tracked_activities.all()), {self.pushups, self.running, squats})

    def test_a_hidden_exercise_stays_off_and_still_syncs(self):
        self.anna.tracked_activities.clear()
        self.running.hidden_by.add(self.anna)
        self.state['entries'] = [self.entry(self.running, TODAY, '3')]
        self.sync()
        self.assertEqual(set(self.anna.tracked_activities.all()), {self.pushups})
        self.assertEqual(self.values(), {('running', TODAY): (Decimal(3), Decimal(3))})

    def test_approves_users_approved_in_paralympia(self):
        waiting = User.objects.create_user(email='Boris@Example.cz', password='secret-password')
        EmailAddress.objects.create(user=waiting, email=waiting.email, verified=True, primary=True)
        self.state['approved_emails'].append('boris@example.cz')
        self.sync()
        waiting.refresh_from_db()
        self.assertTrue(waiting.is_approved)
        self.assertEqual(len(mail.outbox), 1)


class UsageTests(TestCase):
    def test_counts_days_with_records(self):
        admin = User.objects.create_superuser(email='admin@example.cz', password='secret-password')
        anna = create_user()
        pushups = Activity.objects.get(name_cs='Kliky')
        today = timezone.localdate()
        record(anna, pushups, today, 10)
        record(anna, pushups, today - ONE_DAY, 10)
        record(anna, Activity.objects.get(name_cs='Dřepy'), today, 0)
        self.client.force_login(admin)

        response = self.client.get(reverse('usage'))

        self.assertEqual(response.context['active_today'], 1)
        self.assertEqual(response.context['active_last_week'], 1)
        listed = {user.email: user for user in response.context['users']}
        self.assertEqual(listed['anna@example.cz'].logged_days, 2)
        self.assertEqual(listed['anna@example.cz'].last_date, today)


@mock.patch('django.utils.timezone.localdate', lambda *args: TODAY)
class ParalympiaRulesTests(TestCase):
    """A player logs Mr. Paralympia's exercises by its rules on its days."""

    def setUp(self):
        self.anna = create_user(is_paralympia_player=True)
        self.pushups = Activity.objects.get(paralympia_key='pushups')
        self.running = Activity.objects.get(paralympia_key='running')
        Activity.objects.filter(pk=self.pushups.pk).update(paralympia_points=1)
        Activity.objects.filter(pk=self.running.pk).update(paralympia_points=20)
        self.pushups.refresh_from_db()
        self.running.refresh_from_db()
        self.challenge = Challenge.objects.create(
            start_date=MONDAY - datetime.timedelta(days=7),  # today is day 10: minimum 55
            open_from=TODAY - datetime.timedelta(days=5),
            edit_days=5,
            first_day_minimum=10,
            minimum_increment=5,
        )
        self.anna.tracked_activities.remove(self.running)
        self.client.force_login(self.anna)

    def journal(self):
        return Journal(self.anna, [self.pushups, self.running], MONDAY, TODAY, TODAY, self.challenge)

    def test_points_replace_the_goals_on_the_challenge_days(self):
        record(self.anna, self.pushups, TODAY, 35)
        record(self.anna, self.running, TODAY, 1)
        record(self.anna, self.pushups, self.challenge.start_date - ONE_DAY, 50)
        journal = self.journal()

        self.assertEqual(journal.paralympia_points(TODAY), 55)
        self.assertEqual(journal.paralympia_state(TODAY), 'ok')
        self.assertIsNone(journal.goal_for(self.pushups, TODAY))
        self.assertEqual(journal.day_state(self.pushups, TODAY), 'logged')
        self.assertIsNone(journal.progress(self.running, TODAY))
        before_the_start = self.challenge.start_date - ONE_DAY
        self.assertEqual(journal.goal_for(self.pushups, before_the_start).target, 50)

    def test_day_shows_the_points_with_every_exercise(self):
        record(self.anna, self.running, TODAY, 1)
        response = self.client.get(reverse('day'))

        self.assertContains(response, 'id="day-paralympia"')
        self.assertContains(response, f'name="activity-{self.running.id}"')  # switched off, still counts
        section = response.context['sections'][0]
        self.assertEqual(section['paralympia']['points'], 20)
        self.assertEqual(section['paralympia']['minimum'], 55)
        self.assertEqual([row['points'] for row in section['rows']], [1, 20])
        # Four daily defaults and the minimum: the push-ups' own goal gives way to it.
        self.assertEqual(response.context['daily_count'], 5)

    def test_locked_days_stay_as_they_are(self):
        locked_day = TODAY - datetime.timedelta(days=6)
        record(self.anna, self.pushups, locked_day, 20)
        url = reverse('day', args=[locked_day.isoformat()])
        response = self.client.post(url, {f'activity-{self.pushups.id}': '99'}, headers={'X-Autosave': '1'})

        self.assertTrue(response.context['sections'][0]['paralympia']['is_locked'])
        self.assertContains(response, f'name="activity-{self.pushups.id}" value="20"')
        self.assertEqual(Record.objects.get(activity=self.pushups).value, 20)

    def test_units_follow_paralympia(self):
        form = DayForm(
            {f'activity-{self.pushups.id}': '2.5', f'activity-{self.running.id}': '2.25'},
            user=self.anna, activities=[self.pushups, self.running], date=TODAY,
        )
        self.assertEqual(set(form.errors), {f'activity-{self.pushups.id}', f'activity-{self.running.id}'})

    def test_non_players_keep_their_goals(self):
        User.objects.filter(pk=self.anna.pk).update(is_paralympia_player=False)
        response = self.client.get(reverse('day'))
        self.assertNotContains(response, 'id="day-paralympia"')
        self.assertNotContains(response, f'name="activity-{self.running.id}"')

    def test_a_player_hides_an_exercise_they_dont_do(self):
        url = reverse('activities')
        response = self.client.post(url, {'action': 'track', 'activity': self.running.id}, follow=True)
        self.assertEqual(list(self.anna.hidden_activities.all()), [self.running])
        self.assertContains(response, 'skrytý, co zapíšeš v Mr. Paralympia, se počítá dál')
        self.assertNotContains(self.client.get(reverse('day')), f'name="activity-{self.running.id}"')

        # Logged in Mr. Paralympia: the day shows it, and its points count anyway.
        yesterday = TODAY - ONE_DAY
        record(self.anna, self.running, yesterday, 1)
        response = self.client.get(reverse('day', args=[yesterday.isoformat()]))
        self.assertContains(response, f'name="activity-{self.running.id}"')
        journal = Journal(self.anna, [self.pushups], MONDAY, TODAY, TODAY, self.challenge)
        self.assertEqual(journal.paralympia_points(yesterday), 20)

        self.client.post(url, {'action': 'track', 'activity': self.running.id})
        self.assertFalse(self.anna.hidden_activities.exists())
        self.assertTrue(self.anna.tracked_activities.filter(pk=self.running.pk).exists())
        self.assertContains(self.client.get(reverse('day')), f'name="activity-{self.running.id}"')

    def test_overview_and_activities(self):
        record(self.anna, self.pushups, TODAY - ONE_DAY, 60)
        response = self.client.get(reverse('overview'))
        self.assertEqual(response.context['categories'][0]['label'], 'Mr. Paralympia')
        self.assertContains(response, '>60</span>')
        response = self.client.get(reverse('activities'))
        rows = [row for _label, rows in response.context['categories'] for row in rows]
        self.assertEqual(
            {row['activity'] for row in rows if row['is_paralympia']},
            {self.pushups, self.running},
        )
