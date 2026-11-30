"""Compare every review layer's approvals with the sentences as an import
left them (staff/review.py refresh), so the first reviewer in after an
import doesn't wait for it.

    python backend/manage.py refresh_reviews

The import job runs it straight after import_content. Never fails: a layer
it can't refresh now is refreshed by the next page that reads it.
"""
import time

from django.core.management.base import BaseCommand

from owb import languages
from staff import review


class Command(BaseCommand):
    help = "Compare every review layer's approvals with the sentences as they are now."

    def handle(self, *args, **options):
        for layer in (*languages.ORIGINAL, *languages.READING):
            start = time.perf_counter()
            try:
                review.refresh(layer)
            except Exception as e:   # noqa: BLE001 -- the next page refreshes it
                self.stderr.write(f"{layer}: {type(e).__name__}: {e}")
                continue
            self.stdout.write(f"{layer}: {time.perf_counter() - start:.1f} s")
