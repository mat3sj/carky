from django.contrib import admin
from django.shortcuts import redirect
from django.templatetags.static import static as static_url
from django.urls import include, path

from accounts.views import admin_login

urlpatterns = [
    # Browsers that ignore the SVG icon in the page head (Safari) ask for this one.
    path('favicon.ico', lambda request: redirect(static_url('icons/favicon.ico'))),
    # Before the admin's own sign-in page, which has no Google button.
    path('admin/login/', admin_login),
    path('admin/', admin.site.urls),
    path('accounts/', include('allauth.urls')),
    path('', include('accounts.urls')),
    path('', include('habits.urls')),
    path('', include('gym.urls')),
    path('', include('summaries.urls')),
]
