"""Refresh how often each chapter is read (staff/reads.py), daily."""
from django.core.management.base import BaseCommand

from staff import reads


class Command(BaseCommand):
    help = "Count chapter page loads from Cloudflare Web Analytics for the review queue's order."

    def handle(self, *args, **options):
        n = reads.fetch()
        if n is None:
            self.stdout.write("CF_API_TOKEN, CF_ACCOUNT_ID or CF_ANALYTICS_SITE_TAG is not set: nothing fetched.")
        else:
            self.stdout.write(f"{n} chapters counted.")
