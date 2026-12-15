from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils import translation


def send_email(template_prefix, recipients, context):
    """Sends templates/account/email/<template_prefix>_*: text with an HTML alternative, like allauth's emails."""
    path = f'account/email/{template_prefix}'
    subject = ' '.join(render_to_string(f'{path}_subject.txt', context).split())
    message = EmailMultiAlternatives(subject, render_to_string(f'{path}_message.txt', context).strip(), to=recipients)
    message.attach_alternative(render_to_string(f'{path}_message.html', context), 'text/html')
    message.send()


def send_approval_email(user):
    with translation.override(user.language):
        send_email('account_approved', [user.email], {'user': user})


def send_new_registration_email(user):
    """Tells the admins, in the site's language, that the user waits for approval."""
    recipients = [email for _name, email in settings.ADMINS]
    if not recipients:
        return
    with translation.override(settings.LANGUAGE_CODE):
        send_email('new_registration', recipients, {'user': user})
