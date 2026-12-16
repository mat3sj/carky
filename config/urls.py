from django.contrib import admin
from django.urls import include, path

from accounts.views import admin_login

urlpatterns = [
    # Before the admin's own sign-in page, which has no Google button.
    path('admin/login/', admin_login),
    path('admin/', admin.site.urls),
    path('accounts/', include('allauth.urls')),
    path('', include('accounts.urls')),
    path('', include('habits.urls')),
    path('', include('gym.urls')),
]
