from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import formats, timezone
from django.utils.translation import gettext as _

from gym.forms import ExerciseForm, WorkoutForm, repeat_last_workout
from gym.history import History
from gym.models import BODYWEIGHT, TIME, WEIGHT, Exercise, Set, Workout, kg
from habits.progress import ONE_DAY
from habits.templatetags.habits import input_number
from habits.views import parse_date

RECENT_EXERCISES = 10


def last_time_text(history, exercise):
    """last time 2. 12.: 60 kg × 8, 60 kg × 7, or '' for an exercise not done before."""
    last = history.last(exercise)
    if last is None:
        return ''
    date, sets = last
    return _('last time %(date)s: %(sets)s') % {
        'date': formats.date_format(date, 'j. n.'),
        'sets': ', '.join(workout_set.text for workout_set in sets),
    }


def exercise_choices(history, exercises):
    """The exercises for adding one: the recent ones first, then all of them by muscle group."""
    id_2_exercise = {exercise.id: exercise for exercise in exercises}
    recent = [id_2_exercise[exercise_id] for exercise_id in history.recent_exercise_ids()[:RECENT_EXERCISES]]
    choices = [(_('Recently'), recent)] if recent else []
    for group, label in Exercise.MUSCLE_GROUP_CHOICES:
        choices.append((label, [exercise for exercise in exercises if exercise.muscle_group == group]))
    return [(label, group_exercises) for label, group_exercises in choices if group_exercises]


def exercises_for_page(history, exercises):
    """What the page needs to add an exercise without asking the server: its name, kind, link, what was done last
    time, and the first set of last time to start from."""
    data = {}
    for exercise in exercises:
        last = history.last(exercise)
        first_set = last[1][0] if last else None
        data[exercise.id] = {
            'name': exercise.name,
            'kind': exercise.kind,
            'url': reverse('gym_exercise', args=[exercise.id]),
            'last': last_time_text(history, exercise),
            'prefill': {
                'weight': input_number(first_set.weight),
                'reps': input_number(first_set.reps),
                'seconds': input_number(first_set.seconds),
            } if first_set else None,
        }
    return data


def workout_context(user, date, today, errors=(), exercise_form=None):
    workout = Workout.objects \
        .filter(user=user, date=date) \
        .prefetch_related(Prefetch('sets', queryset=Set.objects.select_related('exercise'))) \
        .first()
    sets = list(workout.sets.all()) if workout else []
    history = History(user, before=date)
    exercise_2_sets = {}
    for workout_set in sets:
        exercise_2_sets.setdefault(workout_set.exercise, []).append(workout_set)
    blocks = []
    for exercise, exercise_sets in exercise_2_sets.items():
        best_before = history.best(exercise)
        best_today = max(exercise_sets, key=lambda workout_set: workout_set.measure)
        blocks.append({
            'exercise': exercise,
            'sets': exercise_sets,
            'last': last_time_text(history, exercise),
            'record': best_today if best_before and best_today.measure > best_before.measure else None,
        })
    last_workout = None
    if not sets:
        last_workout = Workout.objects \
            .filter(user=user, date__lt=date, sets__isnull=False) \
            .order_by('-date') \
            .prefetch_related(Prefetch('sets', queryset=Set.objects.select_related('exercise'))) \
            .first()
    exercises = list(Exercise.objects.all())
    return {
        'date': date,
        'today': today,
        'yesterday': today - ONE_DAY,
        'previous_date': date - ONE_DAY,
        'next_date': date + ONE_DAY if date < today else None,
        'workout': workout,
        'version': workout.version if workout else '',
        'note': workout.note if workout else '',
        'blocks': blocks,
        'set_count': len(sets),
        'volume': sum((workout_set.volume for workout_set in sets), Decimal(0)),
        'last_workout': last_workout,
        'last_workout_exercises': list(dict.fromkeys(
            workout_set.exercise.name for workout_set in last_workout.sets.all()
        )) if last_workout else [],
        'exercise_choices': exercise_choices(history, exercises),
        'exercises': exercises_for_page(history, exercises),
        'errors': errors,
        'exercise_form': exercise_form or ExerciseForm(),
        'is_exercise_form_open': exercise_form is not None,
    }


@login_required
def workout(request, date_text=''):
    """A day's workout. The page builds it and sends all of it in the background (static/js/app.js); adding an
    exercise to the list and repeating the last workout are ordinary forms."""
    today = timezone.localdate()
    date = parse_date(date_text, today)
    url = reverse('gym_workout', args=[date.isoformat()])
    exercise_form = None
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'repeat':
            repeat_last_workout(request.user, date)
            return redirect(url)
        if action == 'add_exercise':
            exercise_form = ExerciseForm(request.POST)
            if exercise_form.is_valid():
                exercise = exercise_form.save(commit=False)
                exercise.created_by = request.user
                exercise.save()
                messages.success(request, _('%(name)s added to the list of exercises.') % {'name': exercise.name})
                # The page puts it in the workout, after its unsaved changes, if any.
                return redirect(f'{url}?add={exercise.id}')
        else:
            form = WorkoutForm(request.POST, user=request.user, date=date)
            if form.is_valid():
                form.save()
            is_autosave = request.headers.get('X-Autosave') == '1'
            if not is_autosave and not form.errors:
                return redirect(url)
            context = workout_context(request.user, date, today, errors=form.errors)
            response = render(request, 'gym/_workout_panel.html' if is_autosave else 'gym/workout.html', context)
            response['X-Saved-At'] = context['version']
            return response
    return render(request, 'gym/workout.html', workout_context(request.user, date, today, exercise_form=exercise_form))


def chart(points):
    """An SVG polyline through (date, value) points, oldest first, in a 300 × 100 box."""
    values = [value for _date, value in points]
    low, high = min(values), max(values)
    spread = (high - low) or 1
    step = 300 / (len(points) - 1)
    return ' '.join(
        f'{index * step:.1f},{95 - float((value - low) / spread) * 90:.1f}'
        for index, (_date, value) in enumerate(points)
    )


def records(history, exercise):
    """[(label, text, date)] of the best sets: by weight and estimated one-rep max, by reps, or by time."""
    sets = [
        (date, workout_set)
        for date, workout_sets in history.workouts(exercise)
        for workout_set in workout_sets
    ]
    if not sets:
        return []

    def best(key, label, text):
        date, workout_set = max(sets, key=lambda item: (key(item[1]), -item[0].toordinal()))
        return label, text(workout_set), date

    if exercise.kind == TIME:
        return [best(lambda item: item.seconds or 0, _('Longest'), lambda item: item.text)]
    if exercise.kind == BODYWEIGHT:
        results = [best(lambda item: item.reps or 0, _('Most reps'), lambda item: item.text)]
        if any(workout_set.weight for _date, workout_set in sets):
            results.append(best(lambda item: item.weight or 0, _('Most extra weight'), lambda item: item.text))
        return results
    return [
        best(lambda item: item.weight or 0, _('Heaviest'), lambda item: item.text),
        best(lambda item: item.estimated_max, _('Estimated 1RM'), lambda item: kg(item.estimated_max)),
    ]


@login_required
def exercise(request, exercise_id):
    """How the user's sets of an exercise went over time; everyone sees only their own."""
    exercise = get_object_or_404(Exercise, pk=exercise_id)
    history = History(request.user)
    rows = []
    for date, sets in history.workouts(exercise):
        best_set = max(sets, key=lambda workout_set: workout_set.measure)
        rows.append({
            'date': date,
            'sets': sets,
            'best': best_set,
            'measure': best_set.measure,
            'volume': sum((workout_set.volume for workout_set in sets), Decimal(0)),
        })
    points = [(row['date'], row['measure']) for row in reversed(rows)]
    return render(request, 'gym/exercise.html', {
        'exercise': exercise,
        'rows': rows,
        'records': records(history, exercise),
        'chart': chart(points) if len(points) > 1 else None,
        'chart_low': min(value for _date, value in points) if points else None,
        'chart_high': max(value for _date, value in points) if points else None,
        'first_date': points[0][0] if points else None,
        'is_weight': exercise.kind == WEIGHT,
        'measure_label': {
            WEIGHT: _('estimated 1RM, kg'),
            BODYWEIGHT: _('most reps in a set'),
            TIME: _('longest, s'),
        }[exercise.kind],
    })
