import logging
import time

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import close_old_connections

from habits.paralympia import sync

logger = logging.getLogger('habits.paralympia')

RUNS_BETWEEN_ALL_DAYS = 60


class Command(BaseCommand):
    help = 'Syncs exercises with Mr. Paralympia. With --forever every minute, and all days once an hour.'

    def add_arguments(self, parser):
        parser.add_argument('--forever', action='store_true', help='Keep syncing every minute (the worker).')
        parser.add_argument('--all-days', action='store_true', help='Sync the whole challenge, not only open days.')

    def handle(self, *args, forever=False, all_days=False, **options):
        if not settings.PARALYMPIA_URL:
            logger.info('PARALYMPIA_URL is not set, nothing to sync.')
            while forever:
                time.sleep(3600)
            return
        if not forever:
            sync(all_days=all_days)
            return
        run = 0
        while True:
            close_old_connections()
            try:
                sync(all_days=run % RUNS_BETWEEN_ALL_DAYS == 0)
            except Exception:
                # A network hiccup or a deploy of Mr. Paralympia must not stop the worker.
                logger.exception('Sync with Mr. Paralympia failed')
            run += 1
            time.sleep(60)
