import datetime
from decimal import Decimal

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from gym.models import Exercise, Set, Workout
from habits.models import AT_LEAST, AT_MOST, MONTH, Activity, Goal
from habits.progress import date_range
from habits.tests import create_user, record
from summaries.emails import render, send_due_summaries, unsubscribe_token
from summaries.models import SentSummary
from summaries.stats import QUARTER, YEAR, Summary, bounds, previous_bounds

MARCH_1 = datetime.date(2027, 3, 1)  # a Monday
MARCH_31 = datetime.date(2027, 3, 31)


def at(date, hour):
    return timezone.make_aware(datetime.datetime.combine(date, datetime.time(hour)))


def html_of(message):
    return next(body for body, mimetype in message.alternatives if mimetype == 'text/html')


class PeriodTests(TestCase):
    def test_bounds(self):
        self.assertEqual(bounds(MONTH, MARCH_31), (MARCH_1, MARCH_31))
        self.assertEqual(bounds(QUARTER, datetime.date(2027, 5, 9)),
                         (datetime.date(2027, 4, 1), datetime.date(2027, 6, 30)))
        self.assertEqual(bounds(YEAR, MARCH_1), (datetime.date(2027, 1, 1), datetime.date(2027, 12, 31)))
        self.assertEqual(previous_bounds(QUARTER, datetime.date(2027, 1, 1)),
                         (datetime.date(2026, 10, 1), datetime.date(2026, 12, 31)))


@override_settings(SITE_URL='https://carky.example.cz')
class SummaryTests(TestCase):
    def setUp(self):
        self.anna = create_user()
        self.pushups = Activity.objects.get(name_cs='Kliky')
        self.coffee = Activity.objects.get(name_cs='Káva')
        self.anna.tracked_activities.set([self.pushups, self.coffee])
        Goal.objects.create(user=self.anna, activity=self.pushups, valid_from=datetime.date(2027, 1, 1),
                            direction=AT_LEAST, target=50)
        Goal.objects.create(user=self.anna, activity=self.coffee, valid_from=datetime.date(2027, 1, 1),
                            direction=AT_MOST, target=2)
        # March: push-ups every day but the 10th and 11th, 60 of them from the 20th; coffee 3 cups on the 5th.
        for date in date_range(MARCH_1, MARCH_31):
            if date.day not in (10, 11):
                record(self.anna, self.pushups, date, 60 if date.day >= 20 else 40)
        record(self.anna, self.coffee, datetime.date(2027, 3, 5), 3)
        record(self.anna, self.pushups, datetime.date(2027, 2, 15), 500)

    def test_month(self):
        summary = Summary(self.anna, MONTH, MARCH_1)

        self.assertEqual(len(summary.logged_days), 29)
        self.assertEqual(summary.longest_streak, (20, datetime.date(2027, 3, 12), MARCH_31))
        # Push-ups met on 12 days, the coffee limit kept on 28 of the 29 logged days.
        self.assertEqual(summary.percent(), int((12 + 28) * 100 / 58))
        self.assertEqual(summary.calendar_weeks()[0][0], {'date': MARCH_1, 'level': 1})
        self.assertEqual(summary.calendar_weeks()[1][2], {'date': datetime.date(2027, 3, 10), 'level': 0})
        self.assertEqual(summary.calendar_weeks()[3][0], {'date': datetime.date(2027, 3, 22), 'level': 3})
        rows = {row['activity']: row for row in summary.rows}
        self.assertEqual(rows[self.pushups]['total'], '1\xa0400')
        self.assertEqual(rows[self.pushups]['trend'], '▲ 180 %')
        self.assertEqual(rows[self.pushups]['goal'], '12/31 dní')
        self.assertEqual(rows[self.coffee]['goal'], 'jednou přes limit')
        self.assertEqual(rows[self.coffee]['trend_kind'], 'worse')

    def test_month_email(self):
        subject, text, html, unsubscribe_url = render(Summary(self.anna, MONTH, MARCH_1))

        self.assertEqual(subject, 'Březen 2027 v Čárkách: 29 dní se záznamem')
        self.assertIn('29 dní z 31 se záznamem', html)
        self.assertIn('Kliky: 1\xa0400, ▲ 180 %, 12/31 dní', text)
        self.assertIn(f'href="{unsubscribe_url}"', html)
        self.assertTrue(unsubscribe_url.startswith('https://carky.example.cz/summaries/unsubscribe/'))

    def test_quarter_and_year_emails(self):
        bench = Exercise.objects.get(name_cs='Bench press')
        for date, weight in [(datetime.date(2027, 1, 10), 60), (datetime.date(2027, 3, 10), 70)]:
            workout = Workout.objects.create(user=self.anna, date=date)
            Set.objects.create(workout=workout, exercise=bench, position=0, weight=Decimal(weight), reps=5)

        _subject, _text, html, _url = render(Summary(self.anna, QUARTER, MARCH_1))
        self.assertIn('1. čtvrtletí 2027', html)
        self.assertIn('Bench press', html)
        self.assertIn('70 kg → 81,7 kg', html)

        subject, text, html, _url = render(Summary(self.anna, YEAR, MARCH_1))
        self.assertEqual(subject, 'Tvůj rok 2027 v Čárkách')
        self.assertIn('31 čárek', html)
        self.assertIn('Nejdelší série', text)


@override_settings(SITE_URL='https://carky.example.cz')
class SendingTests(TestCase):
    def setUp(self):
        self.anna = create_user(gets_quarterly_summary=True)
        self.pushups = Activity.objects.get(name_cs='Kliky')
        self.anna.tracked_activities.add(self.pushups)
        record(self.anna, self.pushups, datetime.date(2027, 3, 20), 30)
        self.idle = create_user('idle@example.cz')

    def test_sends_the_biggest_summary_due_once_from_seven(self):
        april_1 = datetime.date(2027, 4, 1)
        send_due_summaries(at(april_1, 6))
        self.assertEqual(mail.outbox, [])

        send_due_summaries(at(april_1, 7))
        self.assertEqual([message.to for message in mail.outbox], [['anna@example.cz']])
        self.assertIn('čtvrtletí', mail.outbox[0].subject)
        self.assertEqual(mail.outbox[0].extra_headers['List-Unsubscribe-Post'], 'List-Unsubscribe=One-Click')
        self.assertEqual(
            set(SentSummary.objects.filter(user=self.anna).values_list('kind', 'is_skipped')),
            {(QUARTER, False), (MONTH, True)},
        )
        # Nothing logged: nothing sent.
        self.assertTrue(SentSummary.objects.get(user=self.idle).is_skipped)

        send_due_summaries(at(april_1 + datetime.timedelta(days=2), 9))
        self.assertEqual(len(mail.outbox), 1)

    def test_only_the_summaries_the_user_wants_and_not_too_late(self):
        self.anna.gets_quarterly_summary = False
        self.anna.save()
        send_due_summaries(at(datetime.date(2027, 4, 1), 8))
        self.assertIn('Březen', mail.outbox[0].subject)

        mail.outbox.clear()
        record(self.anna, self.pushups, datetime.date(2027, 4, 2), 30)
        send_due_summaries(at(datetime.date(2027, 5, 9), 8))  # more than a week after April
        self.assertEqual(mail.outbox, [])


class UnsubscribeTests(TestCase):
    def test_a_get_asks_and_a_post_stops_one_kind(self):
        anna = create_user()
        url = reverse('summary_unsubscribe', args=[unsubscribe_token(anna, MONTH)])

        self.assertContains(self.client.get(url), 'Zrušit měsíční shrnutí?')
        anna.refresh_from_db()
        self.assertTrue(anna.gets_monthly_summary)

        self.assertContains(self.client.post(url), 'Měsíční shrnutí už nepřijdou')
        anna.refresh_from_db()
        self.assertFalse(anna.gets_monthly_summary)
        self.assertTrue(anna.gets_yearly_summary)
        self.assertEqual(self.client.get(reverse('summary_unsubscribe', args=['forged'])).status_code, 404)

    def test_the_profile_sets_them(self):
        anna = create_user()
        self.client.force_login(anna)
        self.client.post(reverse('profile'), {
            'first_name': 'Anna', 'last_name': '', 'nickname': '', 'language': 'cs', 'gets_quarterly_summary': 'on',
        })
        anna.refresh_from_db()
        self.assertEqual(
            (anna.gets_monthly_summary, anna.gets_quarterly_summary, anna.gets_yearly_summary), (False, True, False),
        )
