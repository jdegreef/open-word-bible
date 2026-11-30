"""What the site shows about the people behind the translation, and what
readers tell us about the notes.

A reviewer's name and background are public only with their consent: an
editor records it as a PublicProfile with show_reviews set. A reader who
checks sentences ("Check this sentence") is thanked by name only if they
choose it on their account page (credit). Nothing here changes a review.
"""
from django.conf import settings
from django.db import models


class PublicProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="public_profile")
    slug = models.SlugField(max_length=60, unique=True, null=True, blank=True,
                            help_text="The profile's address, /people/#<slug>; needed to show reviews")
    bio = models.TextField(blank=True, max_length=600, help_text="A sentence or two: training, languages, church")
    show_reviews = models.BooleanField(
        default=False, help_text="The reviewer agreed, in writing, to their name and approvals being public")
    credit = models.BooleanField(default=False, help_text="The reader asked to be thanked by name for their checks")
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.slug or str(self.user)


class NoteVote(models.Model):
    """"Was this note helpful?" on one decision of one sentence. voter is a
    hash of a random id the reader's browser keeps, so a browser votes once
    a note; nothing else about the reader is kept."""
    record_id = models.CharField(max_length=24)
    key = models.CharField(max_length=16, help_text="The decision's id, e.g. m1, r-en-2")
    language = models.CharField(max_length=3)
    helpful = models.BooleanField()
    voter = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["record_id", "key", "voter"], name="one_vote_per_note")]
        indexes = [models.Index(fields=["record_id", "key"])]

    def __str__(self):
        return f"{self.record_id} {self.key} {'+' if self.helpful else '-'}"


class LanguageVote(models.Model):
    """A reader's vote for the next language (/languages/vote/), one per
    browser (voter is a hash of a random id it keeps). A signed-in reader may
    also offer to help review it: then the vote names them, so an editor
    can write to them; nothing else about a reader is kept."""
    language = models.CharField(max_length=3, help_text="ISO 639-3, from data/language_candidates.json")
    voter = models.CharField(max_length=64)
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name="language_offers",
                                 help_text="Set when a signed-in reader offered to help review this language")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["voter"], name="one_language_vote_per_voter")]
        indexes = [models.Index(fields=["language"])]

    def __str__(self):
        return f"{self.language}{' (reviewer)' if self.reviewer_id else ''}"
