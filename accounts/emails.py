from django.conf import settings
from django.core.mail import send_mail
from django.urls import reverse
from django.utils import translation
from django.utils.translation import gettext as _


def send_approval_email(user):
    with translation.override(user.language):
        send_mail(
            _('Čárky: your account is approved'),
            _('An admin approved your account. Sign in here: %(url)s') % {
                'url': settings.SITE_URL + reverse('home'),
            },
            None,
            [user.email],
        )
