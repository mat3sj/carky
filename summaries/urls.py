from django.urls import path

from summaries import views

urlpatterns = [
    path('summaries/unsubscribe/<str:token>/', views.unsubscribe, name='summary_unsubscribe'),
]
