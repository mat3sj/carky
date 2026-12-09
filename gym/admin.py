from django.contrib import admin

from gym.models import Exercise, Set, Workout


@admin.register(Exercise)
class ExerciseAdmin(admin.ModelAdmin):
    list_display = ['name_cs', 'name_en', 'muscle_group', 'kind', 'created_by', 'created_at']
    list_filter = ['muscle_group', 'kind']
    search_fields = ['name_cs', 'name_en']
    readonly_fields = ['created_by', 'created_at']


class SetInline(admin.TabularInline):
    model = Set
    extra = 0
    autocomplete_fields = ['exercise']


@admin.register(Workout)
class WorkoutAdmin(admin.ModelAdmin):
    list_display = ['user', 'date', 'updated_at']
    search_fields = ['user__email']
    date_hierarchy = 'date'
    autocomplete_fields = ['user']
    inlines = [SetInline]
