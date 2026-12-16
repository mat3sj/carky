from django.conf import settings
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import REDIRECT_FIELD_NAME, get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from accounts.forms import ProfileForm


def set_language_cookie(response, language):
    response.set_cookie(settings.LANGUAGE_COOKIE_NAME, language, max_age=365 * 24 * 3600)


@login_required
def profile(request):
    # A copy, so a form that fails validation leaves request.user (sidebar name) as it is saved.
    user = get_user_model().objects.get(pk=request.user.pk)
    form = ProfileForm(request.POST or None, instance=user)
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        messages.success(request, _('Profile saved.'))
        response = redirect('profile')
        set_language_cookie(response, user.language)
        return response
    return render(request, 'accounts/profile.html', {'form': form})


@login_required
def waiting_for_approval(request):
    if request.user.has_app_access:
        return redirect('home')
    return render(request, 'accounts/waiting_for_approval.html')



@staff_member_required
def approvals(request):
    """Accounts with a confirmed email that wait for an admin: approve them, or delete a registration nobody knows."""
    waiting = get_user_model().objects.waiting_for_approval()
    if request.method == 'POST':
        user = get_object_or_404(waiting, id=request.POST['user'])
        if request.POST.get('action') == 'approve':
            user.approve()
            messages.success(request, _('%(user)s approved.') % {'user': user})
        else:
            user.delete()
            messages.success(request, _('Registration %(email)s deleted.') % {'email': user.email})
        return redirect('approvals')
    return render(request, 'accounts/approvals.html', {'waiting': waiting})


@require_POST
def switch_language(request):
    language = request.POST['language']
    if language not in dict(settings.LANGUAGES):
        language = settings.LANGUAGE_CODE
    if request.user.is_authenticated:
        request.user.language = language
        request.user.save(update_fields=['language'])
    next_url = request.POST.get('next', '/')
    if not url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        next_url = '/'
    response = redirect(next_url)
    set_language_cookie(response, language)
    return response


def admin_login(request):
    """Django admin signs in on the app's own sign-in page, so Google works there too, then goes back to the admin."""
    next_url = request.GET.get(REDIRECT_FIELD_NAME, '')
    if not url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        next_url = reverse('admin:index')
    if not request.user.is_authenticated:
        return redirect_to_login(next_url)
    if request.user.is_staff:
        return redirect(next_url)
    messages.error(request, _('Django admin is for admins only.'))
    return redirect('home')
