import collections

from django import forms
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

from gym.models import TIME, Exercise, Set, Workout, tick_off_gym_activity
from habits.forms import simplified

COLUMNS = ['exercise', 'weight', 'reps', 'seconds']


class WorkoutForm:
    """A day's workout the way the page sends it: all of it every time, its sets in order (one value of each of
    COLUMNS per set) and its note. Saving replaces what was there, so a repeated save does no harm."""

    # 57,5 or 57.5 in either language: a phone's keyboard needn't match the language of the app.
    weight_field = forms.DecimalField(min_value=0, max_value=999, decimal_places=2, required=False)
    reps_field = forms.IntegerField(min_value=0, max_value=999, localize=True, required=False)
    seconds_field = forms.IntegerField(min_value=0, max_value=86400, localize=True, required=False)
    note_field = forms.CharField(max_length=2000, required=False)

    def __init__(self, data, *, user, date):
        self.data = data
        self.user = user
        self.date = date
        self.errors = []
        self.sets = []  # unsaved, without a workout
        self.note = ''

    def is_valid(self):
        columns = [self.data.getlist(name) for name in COLUMNS]
        if len({len(column) for column in columns}) != 1:
            self.errors.append(gettext('The workout arrived incomplete. Reload the page.'))
            return False
        exercise_ids = {int(exercise_id) for exercise_id in columns[0] if exercise_id.isdigit()}
        id_2_exercise = Exercise.objects.in_bulk(exercise_ids)
        exercise_2_count = collections.Counter()
        for exercise_id, weight, reps, seconds in zip(*columns):
            exercise = id_2_exercise.get(int(exercise_id)) if exercise_id.isdigit() else None
            if exercise is None:
                self.errors.append(gettext('An exercise is no longer on the list. Reload the page.'))
                continue
            exercise_2_count[exercise] += 1
            try:
                workout_set = self.clean_set(exercise, weight, reps, seconds)
            except ValidationError as error:
                self.errors.append(gettext('%(exercise)s, set %(number)s: %(error)s') % {
                    'exercise': exercise.name,
                    'number': exercise_2_count[exercise],
                    'error': ' '.join(error.messages),
                })
                continue
            if workout_set is not None:
                self.sets.append(workout_set)
        try:
            self.note = self.note_field.clean(self.data.get('note', '')).strip()
        except ValidationError as error:
            self.errors.extend(error.messages)
        return not self.errors

    def clean_set(self, exercise, weight, reps, seconds):
        """A set of the exercise's kind, the other fields dropped; None for a set without reps or seconds."""
        if exercise.kind == TIME:
            seconds = self.seconds_field.clean(seconds)
            return Set(exercise=exercise, seconds=seconds) if seconds else None
        weight = self.weight_field.clean(weight.replace(',', '.'))
        reps = self.reps_field.clean(reps)
        return Set(exercise=exercise, weight=weight or None, reps=reps) if reps else None

    def save(self):
        """The workout as it is now, or None when there is nothing left of it."""
        with transaction.atomic():
            workout = Workout.objects.select_for_update().filter(user=self.user, date=self.date).first()
            if not self.sets and not self.note:
                if workout is not None:
                    workout.delete()
                tick_off_gym_activity(self.user, self.date, has_workout=False)
                return None
            if workout is None:
                try:
                    with transaction.atomic():
                        workout = Workout.objects.create(user=self.user, date=self.date, note=self.note)
                except IntegrityError:  # saved by another request in the meantime
                    workout = Workout.objects.select_for_update().get(user=self.user, date=self.date)
            elif self.is_unchanged(workout):
                return workout
            workout.note = self.note
            workout.save()
            workout.sets.all().delete()
            for position, workout_set in enumerate(self.sets):
                workout_set.workout = workout
                workout_set.position = position
            Set.objects.bulk_create(self.sets)
            tick_off_gym_activity(self.user, self.date, has_workout=bool(self.sets))
            return workout

    def is_unchanged(self, workout):
        def values(sets):
            return [(item.exercise_id, item.weight, item.reps, item.seconds) for item in sets]

        return workout.note == self.note and values(workout.sets.all()) == values(self.sets)


def repeat_last_workout(user, date):
    """Copies the sets of the last workout before the date into the date's workout, if it has none yet."""
    if Set.objects.filter(workout__user=user, workout__date=date).exists():
        return
    last_workout = Workout.objects \
        .filter(user=user, date__lt=date, sets__isnull=False) \
        .order_by('-date') \
        .first()
    if last_workout is None:
        return
    with transaction.atomic():
        workout, _created = Workout.objects.get_or_create(user=user, date=date)
        Set.objects.bulk_create(
            Set(
                workout=workout,
                exercise_id=workout_set.exercise_id,
                position=workout_set.position,
                weight=workout_set.weight,
                reps=workout_set.reps,
                seconds=workout_set.seconds,
            )
            for workout_set in last_workout.sets.all()
        )
        workout.save()  # a new version: drafts made from the empty workout are out of date
        tick_off_gym_activity(user, date, has_workout=True)


class ExerciseForm(forms.ModelForm):
    class Meta:
        model = Exercise
        fields = ['name_cs', 'name_en', 'muscle_group', 'kind']
        labels = {
            'name_cs': _('Name in Czech'),
            'name_en': _('Name in English (optional)'),
            'muscle_group': _('Muscle group'),
            'kind': _('What is logged'),
        }

    def clean(self):
        cleaned_data = super().clean()
        taken_names = {
            simplified(name): exercise
            for exercise in Exercise.objects.all()
            for name in [exercise.name_cs, exercise.name_en]
            if name
        }
        for name_field in ['name_cs', 'name_en']:
            name = cleaned_data.get(name_field)
            existing_exercise = taken_names.get(simplified(name)) if name else None
            if existing_exercise:
                self.add_error(name_field, _('“%(name)s” is already on the list.') % {'name': existing_exercise.name})
        return cleaned_data
