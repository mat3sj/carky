import re

from allauth.account.models import EmailAddress
from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse


def html_of(message):
    return next(body for body, mimetype in message.alternatives if mimetype == 'text/html')


@override_settings(ADMINS=[('Admin', 'admin@example.cz')], SITE_URL='https://carky.example.cz')
class EmailTests(TestCase):
    """Every email has a text body and an HTML version, in the language of whoever reads it."""

    def test_signing_up_confirms_the_email_then_tells_the_admins_in_czech(self):
        password = 'a-long-enough-password'
        self.client.post(reverse('account_signup'), {'email': 'anna@example.cz', 'password1': password, 'password2': password})

        confirmation = mail.outbox[0]
        self.assertEqual((confirmation.to, confirmation.subject), (['anna@example.cz'], 'Potvrď svůj e-mail'))
        activate_url = re.search(r'http://testserver/accounts/confirm-email/[^/\s]+/', confirmation.body).group()
        self.assertIn(f'href="{activate_url}"', html_of(confirmation))

        self.client.get(activate_url)

        notification = mail.outbox[1]
        self.assertEqual(notification.to, ['admin@example.cz'])
        self.assertEqual(notification.subject, 'Nová registrace: anna@example.cz')
        self.assertIn('https://carky.example.cz/admin/accounts/user/?is_approved__exact=0', notification.body)

    def test_approval_comes_in_the_users_language(self):
        anna = get_user_model().objects.create_user(email='anna@example.cz', password='a-long-enough-password', language='en')
        EmailAddress.objects.create(user=anna, email=anna.email, verified=True, primary=True)

        anna.approve()

        message = mail.outbox[0]
        self.assertEqual((message.to, message.subject), (['anna@example.cz'], 'Your account is approved'))
        self.assertIn('Open Čárky: https://carky.example.cz/', message.body)
        self.assertIn('src="https://carky.example.cz/static/icons/apple-touch-icon.png"', html_of(message))
