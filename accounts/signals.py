import logging
import smtplib

from allauth.account.models import EmailAddress
from allauth.account.signals import email_confirmed, user_signed_up
from django.contrib.auth import get_user_model
from django.dispatch import receiver

from accounts.emails import send_new_registration_email

logger = logging.getLogger(__name__)


def notify_admins_if_waiting(user):
    """Admins hear about a user once their email is verified, when they show up in the waiting list."""
    if not get_user_model().objects.waiting_for_approval().filter(pk=user.pk).exists():
        return
    try:
        send_new_registration_email(user)
    except (smtplib.SMTPException, OSError):
        logger.exception('Could not email the admins about %s', user.email)


@receiver(user_signed_up)
def notify_admins_about_signup(request, user, **kwargs):
    """Sign-ups with an email the provider already verified (Google); the others wait for email_confirmed."""
    notify_admins_if_waiting(user)


@receiver(email_confirmed)
def notify_admins_about_confirmed_email(request, email_address, **kwargs):
    is_first_verified_email = not EmailAddress.objects \
        .filter(user_id=email_address.user_id, verified=True) \
        .exclude(pk=email_address.pk) \
        .exists()
    if is_first_verified_email:
        notify_admins_if_waiting(email_address.user)
