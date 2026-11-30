"""Suggestions and questions readers send about a verse. Editors answer
them in the admin (staff/inbox.py); an answer is emailed to the reader."""
from django.conf import settings
from django.contrib.postgres.indexes import GinIndex
from django.db import models


class ReaderMessage(models.Model):
    class Kind(models.TextChoices):
        SUGGESTION = "suggestion", "Suggestion"
        QUESTION = "question", "Question"
        # A reader who reads the original checks one sentence against it
        # (web/reader.js "Check this sentence"): three answers and a note.
        # It is a message for editors, never an approval: only a named
        # reviewer's ReviewEvent approves.
        CHECK = "check", "Sentence check"
        # An offer to review a book in one layer (the site's /review/
        # board): verse is the book's first verse and language the layer
        # (grc, hbo or a reading language). An editor assigns it.
        OFFER = "offer", "Offer to review"

    class Status(models.TextChoices):
        NEW = "new", "New"
        ANSWERED = "answered", "Answered"
        DONE = "done", "Done"
        DECLINED = "declined", "Declined"
        # A fix request was filed from it and is not settled yet: not
        # waiting on an editor, so not counted or alerted as waiting. The
        # reader still sees it as waiting (feedback/views.py).
        FIXING = "fixing", "Awaiting a fix"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reader_messages")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    verse = models.CharField(max_length=16, help_text='A verse id, "JHN.3.16"')
    language = models.CharField(max_length=3, help_text="The language the reader was reading")
    level = models.CharField(max_length=1, blank=True, help_text="L, B or R, if the reader was on one")
    text = models.TextField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.NEW, db_index=True)
    reply = models.TextField(blank=True)
    replied_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                   blank=True, related_name="+")
    replied_at = models.DateTimeField(null=True, blank=True)
    note = models.TextField(blank=True, help_text="For editors only")
    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                    blank=True, related_name="+", help_text="The editor dealing with it")
    assigned_at = models.DateTimeField(null=True, blank=True)
    fixed_at = models.DateTimeField(null=True, blank=True,
                                    help_text="When a fix it led to was merged and the reader was told")
    fix_url = models.URLField(blank=True, help_text="The pull request that made the change")
    fix_issue = models.PositiveIntegerField(null=True, blank=True,
                                            help_text="The fix request filed from it (a GitHub issue number)")
    follow_up = models.TextField(blank=True, help_text="A reply drafted for an editor when the fix was declined")
    returned_at = models.DateTimeField(null=True, blank=True,
                                       help_text="When it came back to New after a declined fix: its wait counts "
                                                 "from here, not from when the reader wrote")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        indexes = [
            # The inbox and the dashboard: messages in one status, oldest or newest first.
            models.Index(fields=["status", "created_at"], name="reader_message_status"),
            # verse__startswith="JHN.": a book's messages (the admin's book page).
            models.Index(fields=["verse"], opclasses=["varchar_pattern_ops"], name="message_verse"),
            # text__icontains: the inbox's search (staff/inbox.py q=).
            GinIndex(fields=["text"], opclasses=["gin_trgm_ops"], name="message_text_trgm"),
        ]
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.get_kind_display()} on {self.verse}"
