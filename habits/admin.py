from django.contrib import admin

from habits.models import Activity, Goal, Record


@admin.register(Activity)
class ActivityAdmin(admin.ModelAdmin):
    list_display = [
        'name_cs', 'name_en', 'category', 'is_default', 'is_private', 'paralympia_key', 'is_gym_log', 'created_by',
        'created_at',
    ]
    list_filter = ['category', 'is_default', 'is_private']
    search_fields = ['name_cs', 'name_en']
    exclude = ['trackers', 'hidden_by']
    readonly_fields = ['is_gym_log', 'created_by', 'created_at']


@admin.register(Goal)
class GoalAdmin(admin.ModelAdmin):
    list_display = ['user', 'activity', 'valid_from', 'direction', 'target', 'period']
    list_filter = ['activity']
    search_fields = ['user__email', 'activity__name_cs']
    autocomplete_fields = ['user', 'activity']


@admin.register(Record)
class RecordAdmin(admin.ModelAdmin):
    list_display = ['user', 'activity', 'date', 'value', 'synced_value', 'updated_at']
    list_filter = ['activity', 'date']
    search_fields = ['user__email', 'activity__name_cs']
    date_hierarchy = 'date'
    autocomplete_fields = ['user', 'activity']
