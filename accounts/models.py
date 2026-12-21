from allauth.account.models import EmailAddress
from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models
from django.utils.translation import gettext_lazy as _

from accounts.emails import send_approval_email


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email, password=None, **extra_fields):
        user = self.model(email=self.normalize_email(email), **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        return self.create_user(
            email,
            password,
            is_staff=True,
            is_superuser=True,
            is_approved=True,
            **extra_fields,
        )

    def waiting_for_approval(self):
        has_verified_email = EmailAddress.objects.filter(user=models.OuterRef('pk'), verified=True)
        return self \
            .filter(models.Exists(has_verified_email), is_approved=False, is_staff=False, is_active=True) \
            .order_by('date_joined')


AVATAR_COLORS = ['#1164a3', '#e01e5a', '#2bac76', '#8a3ffc', '#d97706', '#0f766e', '#b45309']


class User(AbstractUser):
    LANGUAGE_CHOICES = [
        ('cs', 'Čeština'),
        ('en', 'English'),
    ]

    username = None
    email = models.EmailField(_('email'), unique=True)
    nickname = models.CharField(_('nickname'), max_length=30, blank=True)
    language = models.CharField(_('language'), max_length=2, choices=LANGUAGE_CHOICES, default='cs')
    is_approved = models.BooleanField(_('approved'), default=False)
    # Kept up to date by the sync: a paid player of the current Mr. Paralympia challenge with the same email.
    is_paralympia_player = models.BooleanField(_('plays Mr. Paralympia'), default=False)
    # Which summaries of how it went come by email (the summaries app); each email can switch its own off.
    gets_monthly_summary = models.BooleanField(_('monthly summary'), default=True)
    gets_quarterly_summary = models.BooleanField(_('quarterly summary'), default=False)
    gets_yearly_summary = models.BooleanField(_('yearly summary'), default=True)

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = []

    objects = UserManager()

    class Meta:
        ordering = ['first_name', 'last_name']

    def __str__(self):
        return self.get_full_name() or self.email

    @property
    def display_name(self):
        """The nickname where the app greets the user, else the name."""
        return self.nickname or str(self)

    @property
    def initials(self):
        return ''.join(part[0] for part in str(self).split()[:2]).upper()

    @property
    def avatar_color(self):
        return AVATAR_COLORS[self.id % len(AVATAR_COLORS)]

    @property
    def has_app_access(self):
        return self.is_staff or self.is_approved

    def approve(self):
        """Lets the user in and tells them by email."""
        self.is_approved = True
        self.save(update_fields=['is_approved'])
        send_approval_email(self)
