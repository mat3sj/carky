from django.contrib import admin

from summaries.models import SentSummary


@admin.register(SentSummary)
class SentSummaryAdmin(admin.ModelAdmin):
    list_display = ['user', 'kind', 'first_date', 'is_skipped', 'created_at']
    list_filter = ['kind', 'is_skipped', 'first_date']
    search_fields = ['user__email']
