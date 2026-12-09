import datetime
from decimal import Decimal
from unittest import mock

from django.test import TestCase
from django.urls import reverse
from django.utils import translation
from django.utils.datastructures import MultiValueDict

from gym.forms import WorkoutForm, repeat_last_workout
from gym.history import History
from gym.models import BODYWEIGHT, TIME, Exercise, Set, Workout
from habits.models import Activity, Record
from habits.tests import TODAY, create_user

YESTERDAY = TODAY - datetime.timedelta(days=1)


def post_data(sets, note=''):
    """The workout the way the page sends it: one value of exercise, weight, reps and seconds per set."""
    data = MultiValueDict({'note': [note]})
    for name, index in [('exercise', 0), ('weight', 1), ('reps', 2), ('seconds', 3)]:
        data.setlist(name, [str(values[index]) for values in sets])
    return data


def log(user, date, *sets):
    """sets: (exercise, weight, reps, seconds)"""
    workout = Workout.objects.create(user=user, date=date)
    Set.objects.bulk_create(
        Set(workout=workout, exercise=exercise, position=position, weight=weight, reps=reps, seconds=seconds)
        for position, (exercise, weight, reps, seconds) in enumerate(sets)
    )
    return workout


class GymTestCase(TestCase):
    def setUp(self):
        self.user = create_user()
        self.bench = Exercise.objects.get(name_cs='Bench press')
        self.pullups = Exercise.objects.get(name_cs='Shyby')
        self.plank = Exercise.objects.get(name_cs='Plank')
        self.gym = Activity.objects.get(is_gym_log=True)

    def save(self, sets, note='', date=TODAY):
        form = WorkoutForm(post_data(sets, note), user=self.user, date=date)
        self.assertTrue(form.is_valid(), form.errors)
        return form.save()

    def saved_sets(self, date=TODAY):
        return [
            (item.exercise, item.weight, item.reps, item.seconds)
            for item in Set.objects.filter(workout__user=self.user, workout__date=date)
        ]


class WorkoutFormTests(GymTestCase):
    def test_saves_the_sets_in_order_by_their_kind(self):
        self.save([
            (self.bench.id, '60', '8', '99'),
            (self.pullups.id, '', '10', ''),
            (self.pullups.id, '5', '6', ''),
            (self.plank.id, '20', '3', '60'),
        ], note='  Good day  ')

        self.assertEqual(self.saved_sets(), [
            (self.bench, Decimal('60.00'), 8, None),
            (self.pullups, None, 10, None),
            (self.pullups, Decimal('5.00'), 6, None),
            (self.plank, None, None, 60),
        ])
        self.assertEqual(Workout.objects.get().note, 'Good day')

    def test_takes_a_decimal_comma_and_drops_sets_without_reps(self):
        with translation.override('cs'):
            self.save([(self.bench.id, '57,5', '5', ''), (self.bench.id, '60', '', ''), (self.plank.id, '', '', '0')])

        self.assertEqual(self.saved_sets(), [(self.bench, Decimal('57.50'), 5, None)])

    def test_replaces_the_workout_and_ticks_off_the_gym(self):
        self.save([(self.bench.id, '60', '8', '')])
        workout = self.save([(self.bench.id, '62,5', '8', ''), (self.bench.id, '62,5', '7', '')])

        self.assertEqual(workout.sets.count(), 2)
        self.assertEqual(Record.objects.get(user=self.user, activity=self.gym, date=TODAY).value, 1)

    def test_an_empty_workout_is_deleted_with_its_tick(self):
        self.save([(self.bench.id, '60', '8', '')])
        self.assertIsNone(self.save([]))

        self.assertFalse(Workout.objects.exists())
        self.assertFalse(Record.objects.filter(activity=self.gym).exists())

    def test_a_note_alone_is_no_workout_done(self):
        self.save([], note='Sore back, skipped')

        self.assertEqual(Workout.objects.get().note, 'Sore back, skipped')
        self.assertFalse(Record.objects.filter(activity=self.gym).exists())

    def test_saving_the_same_again_keeps_the_version(self):
        sets = [(self.bench.id, '60', '8', '')]
        version = self.save(sets).version
        self.assertEqual(self.save(sets).version, version)

    def test_bad_values_save_nothing(self):
        self.save([(self.bench.id, '60', '8', '')])
        form = WorkoutForm(
            post_data([(self.bench.id, 'abc', '8', ''), (self.bench.id, '60', '-1', '')]), user=self.user, date=TODAY,
        )

        self.assertFalse(form.is_valid())
        self.assertEqual(len(form.errors), 2)
        self.assertEqual(self.saved_sets(), [(self.bench, Decimal('60.00'), 8, None)])

    def test_unknown_exercise_and_uneven_lists(self):
        self.assertFalse(WorkoutForm(post_data([(9999, '60', '8', '')]), user=self.user, date=TODAY).is_valid())
        data = post_data([(self.bench.id, '60', '8', '')])
        data.setlist('reps', ['8', '8'])
        self.assertFalse(WorkoutForm(data, user=self.user, date=TODAY).is_valid())


class RepeatTests(GymTestCase):
    def test_copies_the_last_workout_into_an_empty_day(self):
        log(self.user, TODAY - datetime.timedelta(days=5), (self.pullups, None, 3, None))
        log(self.user, YESTERDAY - datetime.timedelta(days=1), (self.bench, Decimal(60), 8, None), (self.plank, None, None, 45))
        repeat_last_workout(self.user, TODAY)

        self.assertEqual(self.saved_sets(), [(self.bench, Decimal('60.00'), 8, None), (self.plank, None, None, 45)])
        self.assertTrue(Record.objects.filter(user=self.user, activity=self.gym, date=TODAY).exists())

    def test_never_into_a_workout_with_sets(self):
        log(self.user, YESTERDAY, (self.bench, Decimal(60), 8, None))
        log(self.user, TODAY, (self.pullups, None, 5, None))
        repeat_last_workout(self.user, TODAY)

        self.assertEqual(self.saved_sets(), [(self.pullups, None, 5, None)])


class HistoryTests(GymTestCase):
    def test_last_time_and_best(self):
        log(self.user, TODAY - datetime.timedelta(days=7), (self.bench, Decimal(100), 5, None))
        log(self.user, YESTERDAY, (self.bench, Decimal(60), 8, None), (self.bench, Decimal(60), 7, None))
        log(create_user('boris@example.cz'), YESTERDAY, (self.bench, Decimal(200), 5, None))
        history = History(self.user, before=TODAY)

        date, sets = history.last(self.bench)
        self.assertEqual((date, [item.reps for item in sets]), (YESTERDAY, [8, 7]))
        self.assertEqual(history.best(self.bench).estimated_max, Decimal('116.7'))  # 100 × (1 + 5 / 30)
        self.assertEqual(history.recent_exercise_ids(), [self.bench.id])
        self.assertIsNone(History(self.user, before=TODAY - datetime.timedelta(days=7)).last(self.bench))

    def test_measures_by_kind(self):
        self.assertEqual(Set(exercise=self.bench, weight=Decimal(80), reps=1).measure, Decimal(80))
        self.assertEqual(Set(exercise=self.pullups, weight=Decimal(10), reps=6).measure, 6)
        self.assertEqual(Set(exercise=self.plank, seconds=90).measure, 90)
        with translation.override('cs'):
            self.assertEqual(Set(exercise=self.bench, weight=Decimal('57.5'), reps=5).text, '57,5 kg × 5')
            self.assertEqual(Set(exercise=self.pullups, weight=Decimal(10), reps=6).text, '+10 kg × 6')
            self.assertEqual(Set(exercise=self.pullups, reps=6).text, '6')


@mock.patch('django.utils.timezone.localdate', lambda *args: TODAY)
class GymViewsTests(GymTestCase):
    def setUp(self):
        super().setUp()
        # Pages come in the user's language.
        self.user.language = 'en'
        self.user.save(update_fields=['language'])
        self.client.force_login(self.user)
        self.url = reverse('gym_workout', args=[TODAY.isoformat()])

    def test_autosave_answers_with_the_panel_and_the_version(self):
        response = self.client.post(self.url, post_data([(self.bench.id, '60', '8', '')]), HTTP_X_AUTOSAVE='1')

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'gym/_workout_panel.html')
        self.assertEqual(response['X-Saved-At'], Workout.objects.get().version)
        self.assertContains(response, 'id="gym-meta-%d"' % self.bench.id)

    def test_autosave_with_an_error_shows_it(self):
        response = self.client.post(self.url, post_data([(self.bench.id, 'x', '8', '')]), HTTP_X_AUTOSAVE='1')

        self.assertEqual(response['X-Saved-At'], '')
        self.assertEqual(len(response.context['errors']), 1)

    def test_a_plain_post_redirects(self):
        response = self.client.post(self.url, post_data([(self.bench.id, '60', '8', '')]))
        self.assertRedirects(response, self.url)

    def test_shows_last_time_and_a_new_record(self):
        log(self.user, YESTERDAY, (self.bench, Decimal(60), 8, None))
        log(self.user, TODAY, (self.bench, Decimal(65), 8, None))

        block = self.client.get(self.url).context['blocks'][0]
        self.assertIn('60 kg × 8', block['last'])
        self.assertEqual(block['record'].weight, Decimal(65))

    def test_a_first_time_is_no_record(self):
        log(self.user, TODAY, (self.bench, Decimal(65), 8, None))
        self.assertIsNone(self.client.get(self.url).context['blocks'][0]['record'])

    def test_offers_to_repeat_the_last_workout_only_on_an_empty_day(self):
        log(self.user, YESTERDAY, (self.bench, Decimal(60), 8, None), (self.bench, Decimal(60), 8, None))
        response = self.client.get(self.url)
        self.assertEqual(response.context['last_workout_exercises'], [self.bench.name])

        self.client.post(self.url, {'action': 'repeat'})
        self.assertIsNone(self.client.get(self.url).context['last_workout'])

    def test_prefills_an_exercise_from_its_first_set_last_time(self):
        log(self.user, YESTERDAY, (self.bench, Decimal('57.5'), 8, None), (self.bench, Decimal(60), 6, None))
        exercises = self.client.get(self.url).context['exercises']

        self.assertEqual(exercises[self.bench.id]['prefill'], {'weight': '57.5', 'reps': '8', 'seconds': ''})
        self.assertIsNone(exercises[self.plank.id]['prefill'])

    def test_adds_an_exercise_to_the_list(self):
        response = self.client.post(self.url, {
            'action': 'add_exercise', 'name_cs': 'Přítahy T-osy', 'name_en': '', 'muscle_group': 'back', 'kind': 'weight',
        })

        exercise = Exercise.objects.get(name_cs='Přítahy T-osy')
        self.assertEqual(exercise.created_by, self.user)
        self.assertRedirects(response, f'{self.url}?add={exercise.id}')

    def test_an_exercise_already_on_the_list_is_refused(self):
        response = self.client.post(self.url, {
            'action': 'add_exercise', 'name_cs': 'bench PRESS', 'name_en': '', 'muscle_group': 'chest', 'kind': 'weight',
        })

        self.assertTrue(response.context['is_exercise_form_open'])
        self.assertTrue(response.context['exercise_form'].errors['name_cs'])

    def test_the_exercise_page_shows_only_own_sets(self):
        log(self.user, YESTERDAY - datetime.timedelta(days=2), (self.bench, Decimal(100), 5, None))
        log(self.user, YESTERDAY, (self.bench, Decimal(105), 3, None))
        log(create_user('boris@example.cz'), YESTERDAY, (self.bench, Decimal(200), 5, None))

        response = self.client.get(reverse('gym_exercise', args=[self.bench.id]))

        self.assertEqual([row['date'] for row in response.context['rows']], [YESTERDAY, YESTERDAY - datetime.timedelta(days=2)])
        records = {label: (text, date) for label, text, date in response.context['records']}
        self.assertEqual(records['Heaviest'], ('105 kg × 3', YESTERDAY))
        self.assertEqual(records['Estimated 1RM'], ('116.7 kg', YESTERDAY - datetime.timedelta(days=2)))
        self.assertTrue(response.context['chart'])
        self.assertNotContains(response, '200 kg')

    def test_my_day_links_the_gym_and_never_ticks_it_by_hand(self):
        self.gym.trackers.add(self.user)
        day_url = reverse('day', args=[TODAY.isoformat()])
        self.client.post(day_url, {f'activity-{self.gym.id}': 'on'})
        self.assertFalse(Record.objects.filter(activity=self.gym).exists())

        log(self.user, TODAY, (self.bench, Decimal(60), 8, None), (self.bench, Decimal(60), 8, None))
        rows = [row for section in self.client.get(day_url).context['sections'] for row in section['rows']]
        gym_row = next(row for row in rows if row['activity'] == self.gym)
        self.assertEqual((gym_row['gym']['exercise_count'], gym_row['gym']['set_count']), (1, 2))

    def test_the_menu_shows_the_gym_to_those_who_track_it(self):
        self.assertNotContains(self.client.get(reverse('overview')), 'href="/gym/"')
        self.gym.trackers.add(self.user)
        self.assertContains(self.client.get(reverse('overview')), 'href="/gym/"')
