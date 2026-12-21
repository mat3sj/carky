from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from accounts.models import User


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    ordering = ['-date_joined']
    list_display = ['email', 'first_name', 'last_name', 'is_approved', 'is_paralympia_player', 'date_joined']
    list_filter = ['is_approved', 'is_paralympia_player', 'is_staff', 'is_active']
    search_fields = ['email', 'first_name', 'last_name']
    actions = ['approve']
    fieldsets = [
        (None, {'fields': ['email', 'password']}),
        ('Profile', {'fields': ['first_name', 'last_name', 'nickname', 'language']}),
        ('Access', {'fields': ['is_approved', 'is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions']}),
        ('Mr. Paralympia', {'fields': ['is_paralympia_player']}),
        ('Summaries', {'fields': ['gets_monthly_summary', 'gets_quarterly_summary', 'gets_yearly_summary']}),
        ('Dates', {'fields': ['last_login', 'date_joined']}),
    ]
    add_fieldsets = [
        (None, {'classes': ['wide'], 'fields': ['email', 'password1', 'password2']}),
    ]

    @admin.action(description='Approve selected users')
    def approve(self, request, queryset):
        users = list(queryset.filter(is_approved=False))
        for user in users:
            user.approve()
        self.message_user(request, f'Users approved: {len(users)}.')
