import collections

from gym.models import Set


class History:
    """A user's sets of every exercise, from workouts before a day (or all of them): what they did last time and
    the best they have done."""

    def __init__(self, user, before=None):
        sets = Set.objects \
            .filter(workout__user=user) \
            .select_related('workout', 'exercise') \
            .order_by('-workout__date', 'position')
        if before is not None:
            sets = sets.filter(workout__date__lt=before)
        # exercise id → [(date, [sets])], the newest workout first
        self.exercise_id_2_workouts = collections.defaultdict(list)
        for workout_set in sets:
            workouts = self.exercise_id_2_workouts[workout_set.exercise_id]
            if not workouts or workouts[-1][0] != workout_set.workout.date:
                workouts.append((workout_set.workout.date, []))
            workouts[-1][1].append(workout_set)

    def workouts(self, exercise):
        return self.exercise_id_2_workouts.get(exercise.id, [])

    def last(self, exercise):
        """(date, sets) of the last workout with the exercise, or None."""
        workouts = self.workouts(exercise)
        return workouts[0] if workouts else None

    def best(self, exercise):
        """The best set ever by the exercise's measure, or None."""
        sets = [workout_set for _date, sets in self.workouts(exercise) for workout_set in sets]
        return max(sets, key=lambda workout_set: workout_set.measure, default=None)

    def recent_exercise_ids(self):
        """The exercises done, the most recent first."""
        dated = [(workouts[0][0], exercise_id) for exercise_id, workouts in self.exercise_id_2_workouts.items()]
        return [exercise_id for _date, exercise_id in sorted(dated, reverse=True)]
