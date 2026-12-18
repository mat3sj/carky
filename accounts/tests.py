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
        self.assertIn('https://carky.example.cz/approvals/', notification.body)

    def test_approval_comes_in_the_users_language(self):
        anna = get_user_model().objects.create_user(email='anna@example.cz', password='a-long-enough-password', language='en')
        EmailAddress.objects.create(user=anna, email=anna.email, verified=True, primary=True)

        anna.approve()

        message = mail.outbox[0]
        self.assertEqual((message.to, message.subject), (['anna@example.cz'], 'Your account is approved'))
        self.assertIn('Open Čárky: https://carky.example.cz/', message.body)
        self.assertIn('src="https://carky.example.cz/static/icons/apple-touch-icon.png"', html_of(message))


def create_user(email, is_verified=True, **fields):
    user = get_user_model().objects.create_user(email, **fields)
    EmailAddress.objects.create(user=user, email=email, verified=is_verified, primary=True)
    return user


class ApprovalsTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser('admin@example.cz')
        self.anna = create_user('anna@example.cz', is_approved=True)
        self.boris = create_user('boris@example.cz')
        self.spam = create_user('spam@example.cz', is_verified=False)
        self.client.force_login(self.admin)

    def test_lists_only_verified_accounts_waiting_for_approval(self):
        response = self.client.get(reverse('approvals'))

        self.assertEqual(list(response.context['waiting']), [self.boris])
        self.assertContains(response, 'boris@example.cz')
        self.assertNotContains(response, 'spam@example.cz')

    def test_approving_lets_them_in_and_sends_an_email(self):
        self.client.post(reverse('approvals'), {'user': self.boris.id, 'action': 'approve'})

        self.boris.refresh_from_db()
        self.assertTrue(self.boris.is_approved)
        self.assertEqual(mail.outbox[0].to, ['boris@example.cz'])

    def test_rejecting_deletes_the_registration(self):
        self.client.post(reverse('approvals'), {'user': self.boris.id, 'action': 'reject'})

        self.assertFalse(get_user_model().objects.filter(email='boris@example.cz').exists())

    def test_only_waiting_accounts_can_be_approved_or_rejected(self):
        for user in [self.anna, self.spam, self.admin]:
            response = self.client.post(reverse('approvals'), {'user': user.id, 'action': 'reject'})
            self.assertEqual(response.status_code, 404)
        self.assertEqual(get_user_model().objects.count(), 4)

    def test_is_for_admins_only(self):
        self.client.force_login(self.anna)

        self.client.post(reverse('approvals'), {'user': self.boris.id, 'action': 'approve'})

        self.boris.refresh_from_db()
        self.assertFalse(self.boris.is_approved)


class AdminLoginTests(TestCase):
    """Django admin signs in on the app's sign-in page, which has the Google button."""

    def test_sends_anonymous_visitors_to_the_apps_sign_in_page(self):
        response = self.client.get('/admin/')
        response = self.client.get(response.url)

        self.assertRedirects(response, '/accounts/login/?next=/admin/', fetch_redirect_response=False)

    def test_takes_admins_on_to_where_they_were_going(self):
        self.client.force_login(get_user_model().objects.create_superuser('admin@example.cz'))

        response = self.client.get('/admin/login/', {'next': '/admin/accounts/user/'})

        self.assertRedirects(response, '/admin/accounts/user/', fetch_redirect_response=False)

    def test_never_leaves_the_site(self):
        self.client.force_login(get_user_model().objects.create_superuser('admin@example.cz'))

        response = self.client.get('/admin/login/', {'next': 'https://evil.example.com/'})

        self.assertRedirects(response, '/admin/', fetch_redirect_response=False)

    def test_sends_users_who_are_not_admins_home(self):
        user = get_user_model().objects.create_user('anna@example.cz', is_approved=True)
        EmailAddress.objects.create(user=user, email=user.email, verified=True, primary=True)
        self.client.force_login(user)

        response = self.client.get('/admin/login/', {'next': '/admin/'})

        self.assertRedirects(response, reverse('home'), fetch_redirect_response=False)


class NicknameTests(TestCase):
    def setUp(self):
        self.anna = create_user('anna@example.cz', is_approved=True, first_name='Anna', last_name='Nová')
        self.client.force_login(self.anna)

    def test_the_sidebar_shows_the_name_until_a_nickname_is_saved(self):
        self.assertContains(self.client.get(reverse('profile')), '<span>Anna Nová</span>')

        self.client.post(reverse('profile'), {'first_name': 'Anna', 'last_name': 'Nová', 'nickname': 'Čárkařka', 'language': 'cs'})

        self.anna.refresh_from_db()
        self.assertEqual(self.anna.nickname, 'Čárkařka')
        self.assertContains(self.client.get(reverse('profile')), '<span>Čárkařka</span>')


class FaviconTests(TestCase):
    def test_pages_link_the_icon(self):
        response = self.client.get(reverse('account_login'))

        self.assertContains(response, 'rel="icon" href="/static/icons/favicon.ico"')
        self.assertContains(response, 'rel="icon" href="/static/icons/favicon.svg" type="image/svg+xml"')

    def test_favicon_ico_leads_to_the_icon_for_signed_in_users_too(self):
        self.client.force_login(get_user_model().objects.create_user('anna@example.cz'))

        response = self.client.get('/favicon.ico')

        self.assertRedirects(response, '/static/icons/favicon.ico', fetch_redirect_response=False)
