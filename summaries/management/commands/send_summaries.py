import datetime

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from summaries.emails import send_due_summaries, send_summary
from summaries.stats import KINDS, Summary, previous_bounds


class Command(BaseCommand):
    help = ('Sends the summary emails that are due (the worker does it every hour). With --user, sends one summary '
            'to look at, whatever the user set and whether it went already.')

    def add_arguments(self, parser):
        parser.add_argument('--user', help='Email of the user whose summary to send.')
        parser.add_argument('--kind', choices=KINDS, default='month')
        parser.add_argument('--date', help='A day in the period, YYYY-MM-DD; the last one by default.')
        parser.add_argument('--to', help='Send it here instead of to the user.')

    def handle(self, *args, user=None, kind='month', date=None, to=None, **options):
        if user is None:
            send_due_summaries()
            return
        found = get_user_model().objects.filter(email__iexact=user).first()
        if found is None:
            raise CommandError(f'No user {user}.')
        if date:
            day = datetime.date.fromisoformat(date)
        else:
            day = previous_bounds(kind, timezone.localdate())[0]
        summary = Summary(found, kind, day)
        send_summary(summary, to=to)
        self.stdout.write(f'Sent the {kind} summary from {summary.first_date} to {to or found.email}.')
