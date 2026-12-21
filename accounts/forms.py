import http.client
import json
import logging
import urllib.parse
import urllib.request

from allauth.account.forms import SignupForm as AllauthSignupForm
from django import forms
from django.conf import settings
from django.utils.translation import gettext_lazy as _

from accounts.models import User

logger = logging.getLogger(__name__)

TURNSTILE_VERIFY_URL = 'https://challenges.cloudflare.com/turnstile/v0/siteverify'


def is_turnstile_token_valid(token):
    """Fails closed: when Cloudflare can't be asked, the sign-up is refused with a form error."""
    payload = urllib.parse.urlencode({
        'secret': settings.TURNSTILE_SECRET_KEY,
        'response': token,
    }).encode()
    try:
        with urllib.request.urlopen(TURNSTILE_VERIFY_URL, payload, timeout=10) as response:
            return json.load(response)['success'] is True
    except (OSError, http.client.HTTPException, ValueError, KeyError):
        logger.exception('Turnstile verification failed')
        return False


class SignupForm(AllauthSignupForm):
    turnstile_site_key = settings.TURNSTILE_SITE_KEY

    def clean(self):
        cleaned_data = super().clean()
        if settings.TURNSTILE_SECRET_KEY:
            token = self.data.get('cf-turnstile-response', '')
            if not token or not is_turnstile_token_valid(token):
                raise forms.ValidationError(_('The anti-bot check failed. Reload the page and try again.'))
        return cleaned_data


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = [
            'first_name', 'last_name', 'nickname', 'language',
            'gets_monthly_summary', 'gets_quarterly_summary', 'gets_yearly_summary',
        ]
