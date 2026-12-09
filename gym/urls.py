from django.urls import path

from gym import views

urlpatterns = [
    path('gym/', views.workout, name='gym_workout'),
    path('gym/<str:date_text>/', views.workout, name='gym_workout'),
    path('gym/exercises/<int:exercise_id>/', views.exercise, name='gym_exercise'),
]
