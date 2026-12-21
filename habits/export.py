"""Everything a user logged, as an Excel workbook: days × activities, every record, goals and the gym log."""
import io

from django.utils.translation import gettext as _
from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from gym.models import Set
from habits.amounts import plain
from habits.models import Activity, Goal, Record

DATE_FORMAT = 'd. m. yyyy'
CONTENT_TYPE = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def number(value):
    """A whole number as an int, so Excel doesn't show 50 as 50,00."""
    if value is None:
        return None
    value = plain(value)
    return int(value) if value == value.to_integral_value() else float(value)


def activity_label(activity):
    if activity.unit and not activity.is_yes_no:
        return f'{activity.name} ({activity.unit})'
    return activity.name


def add_sheet(workbook, title, header, rows, widths, frozen='A2'):
    sheet = workbook.create_sheet(title)
    sheet.append(header)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for row in rows:
        sheet.append(row)
    for column, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(column)].width = width
    for cell in sheet['A'][1:]:
        if cell.value is not None:
            cell.number_format = DATE_FORMAT
    sheet.freeze_panes = frozen
    if sheet.max_row > 1:
        sheet.auto_filter.ref = sheet.dimensions
    return sheet


def by_day_sheet(workbook, records):
    """A row a day with something logged, a column an activity: what a chart or a pivot table starts from."""
    categories = [category for category, _label in Activity.CATEGORY_CHOICES]
    activities = sorted(
        {record.activity for record in records},
        key=lambda activity: (categories.index(activity.category), activity.order, activity.name),
    )
    column = {activity.id: index for index, activity in enumerate(activities)}
    date_2_values = {}
    for record in records:
        values = date_2_values.setdefault(record.date, [None] * len(activities))
        values[column[record.activity_id]] = number(record.value)
    add_sheet(
        workbook,
        _('By day'),
        [_('Date')] + [activity_label(activity) for activity in activities],
        [[date] + values for date, values in sorted(date_2_values.items())],
        [12] + [max(10, len(activity_label(activity)) + 2) for activity in activities],
        frozen='B2',
    )


def records_sheet(workbook, records):
    add_sheet(
        workbook,
        _('Records'),
        [_('Date'), _('Category'), _('Activity'), _('Value'), _('Unit')],
        [
            [
                record.date,
                record.activity.get_category_display(),
                record.activity.name,
                number(record.value),
                None if record.activity.is_yes_no else record.activity.unit or None,
            ]
            for record in records
        ],
        [12, 14, 28, 10, 8],
    )


def goals_sheet(workbook, user):
    goals = Goal.objects.filter(user=user).select_related('activity').order_by('activity__name_cs', 'valid_from')
    add_sheet(
        workbook,
        _('Goals'),
        [_('Valid from'), _('Activity'), _('Goal')],
        [[goal.valid_from, goal.activity.name, str(goal)] for goal in goals],
        [12, 28, 30],
    )


def gym_sheet(workbook, user):
    sets = Set.objects \
        .filter(workout__user=user) \
        .select_related('workout', 'exercise') \
        .order_by('workout__date', 'position')
    rows = []
    last_workout_id = None
    for gym_set in sets:
        is_first = gym_set.workout_id != last_workout_id
        last_workout_id = gym_set.workout_id
        rows.append([
            gym_set.workout.date,
            gym_set.exercise.name,
            gym_set.exercise.get_muscle_group_display(),
            number(gym_set.weight),
            gym_set.reps,
            gym_set.seconds,
            gym_set.workout.note if is_first else None,
        ])
    if rows:
        add_sheet(
            workbook,
            _('Gym'),
            [_('Date'), _('Exercise'), _('Muscle group'), 'kg', _('Reps'), _('Seconds'), _('Note')],
            rows,
            [12, 28, 12, 8, 11, 9, 40],
        )


def export_workbook(user):
    """The user's whole history as .xlsx bytes, in the active language."""
    records = list(
        Record.objects
        .filter(user=user, value__gt=0)
        .select_related('activity')
        .order_by('date', 'activity__order', 'activity__name_cs')
    )
    workbook = Workbook()
    workbook.remove(workbook.active)
    by_day_sheet(workbook, records)
    records_sheet(workbook, records)
    goals_sheet(workbook, user)
    gym_sheet(workbook, user)
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()
