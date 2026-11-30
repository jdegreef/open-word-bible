from django.contrib import admin

from .models import LanguageVote, NoteVote, PublicProfile


@admin.register(PublicProfile)
class PublicProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "slug", "show_reviews", "credit", "updated_at")
    list_filter = ("show_reviews", "credit")
    search_fields = ("user__email", "user__first_name", "slug")
    raw_id_fields = ("user",)


@admin.register(NoteVote)
class NoteVoteAdmin(admin.ModelAdmin):
    """The notes readers found least helpful first: the ones to rewrite."""
    list_display = ("record_id", "key", "language", "helpful", "created_at")
    list_filter = ("helpful", "language")
    search_fields = ("record_id",)


@admin.register(LanguageVote)
class LanguageVoteAdmin(admin.ModelAdmin):
    """Who offered to review a language: write to them when it starts."""
    list_display = ("language", "reviewer", "created_at")
    list_filter = ("language",)
    search_fields = ("language", "reviewer__email")
    raw_id_fields = ("reviewer",)
