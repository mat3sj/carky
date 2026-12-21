from django.urls import path

from habits import views

urlpatterns = [
    path('', views.home, name='home'),
    path('day/', views.day, name='day'),
    path('day/<str:date_text>/', views.day, name='day'),
    path('overview/', views.overview, name='overview'),
    path('activities/', views.activities, name='activities'),
    path('export/', views.export, name='export'),
    path('usage/', views.usage, name='usage'),
    path('usage/<int:user_id>/', views.user_overview, name='user_overview'),
]
