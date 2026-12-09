import logging
import smtplib

from allauth.account.models import EmailAddress
from allauth.account.signals import email_confirmed, user_signed_up
from django.contrib.auth import get_user_model
from django.core.mail import mail_admins
from django.dispatch import receiver
from django.urls import reverse

logger = logging.getLogger(__name__)


def notify_admins_if_waiting(request, user):
    """Admins hear about a user once their email is verified, when they show up in the waiting list."""
    if not get_user_model().objects.waiting_for_approval().filter(pk=user.pk).exists():
        return
    approval_url = request.build_absolute_uri(reverse('admin:accounts_user_changelist') + '?is_approved__exact=0')
    try:
        mail_admins(
            f'New registration: {user.email}',
            f'{user.email} signed up and waits for approval.\n\n{approval_url}',
        )
    except (smtplib.SMTPException, OSError):
        logger.exception('Could not email the admins about %s', user.email)


@receiver(user_signed_up)
def notify_admins_about_signup(request, user, **kwargs):
    """Sign-ups with an email the provider already verified (Google); the others wait for email_confirmed."""
    notify_admins_if_waiting(request, user)


@receiver(email_confirmed)
def notify_admins_about_confirmed_email(request, email_address, **kwargs):
    is_first_verified_email = not EmailAddress.objects \
        .filter(user_id=email_address.user_id, verified=True) \
        .exclude(pk=email_address.pk) \
        .exists()
    if is_first_verified_email:
        notify_admins_if_waiting(request, email_address.user)
