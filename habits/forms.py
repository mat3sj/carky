import unicodedata
from decimal import Decimal

from django import forms
from django.utils.translation import gettext_lazy as _

from habits.amounts import plain
from habits.models import DAY, DIRECTION_CHOICES, PERIOD_CHOICES, Activity, Goal, Record
from habits.progress import ONE_DAY


def field_name(activity):
    return f'activity-{activity.id}'


class DayForm(forms.Form):
    """One value per tracked activity for one day of one user; only values that changed are written."""

    def __init__(self, *args, user, activities, date, is_paralympia_locked=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.activities = activities
        self.date = date
        self.activity_id_2_record = {
            record.activity_id: record
            for record in Record.objects.filter(user=user, activity__in=activities, date=date)
        }
        for activity in activities:
            record = self.activity_id_2_record.get(activity.id)
            value = record.value if record else Decimal(0)
            if activity.is_yes_no:
                field = forms.BooleanField(required=False, initial=bool(value))
            else:
                field = forms.DecimalField(
                    min_value=0,
                    max_value=99999,
                    decimal_places=activity.decimal_places,
                    required=False,
                    localize=True,
                    initial=plain(value),
                    widget=forms.TextInput(attrs={'inputmode': 'decimal', 'autocomplete': 'off'}),
                )
            field.label = activity.name
            # A day Mr. Paralympia has locked stays as it is there, and the gym log ticks off its activity; a
            # disabled field keeps its initial value.
            field.disabled = (is_paralympia_locked and activity.paralympia_points is not None) or activity.is_gym_log
            self.fields[field_name(activity)] = field

    def field_for(self, activity):
        return self[field_name(activity)]

    def save(self):
        for activity in self.activities:
            value = Decimal(self.cleaned_data[field_name(activity)] or 0)
            record = self.activity_id_2_record.get(activity.id)
            if value != (record.value if record else 0):
                # Another request may have added the record since this form read the day: the page sends a beacon when
                # it is left, even with an autosave on the way, and the sync writes records too.
                Record.objects.update_or_create(
                    user=self.user,
                    activity=activity,
                    date=self.date,
                    defaults={'value': value},
                )


class GoalForm(forms.Form):
    direction = forms.ChoiceField(label=_('Goal'), choices=DIRECTION_CHOICES, required=False)
    target = forms.DecimalField(
        label=_('How much'),
        min_value=0,
        max_value=999999,
        decimal_places=2,
        required=False,
        localize=True,
        widget=forms.TextInput(attrs={'inputmode': 'decimal', 'autocomplete': 'off'}),
    )
    period = forms.ChoiceField(label=_('Per'), choices=PERIOD_CHOICES)

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get('direction') and cleaned_data.get('target') is None:
            self.add_error('target', _('Enter how much.'))
        if not cleaned_data.get('direction'):
            cleaned_data['target'] = None
            cleaned_data['period'] = DAY
        return cleaned_data

    def save(self, user, activity, journal):
        """A change starts today. Going back to yesterday's goal drops today's change instead of repeating it."""
        today = journal.today
        goal = Goal(user=user, activity=activity, valid_from=today, **self.cleaned_data)
        Goal.objects.filter(user=user, activity=activity, valid_from=today).delete()
        yesterdays_goal = journal.goal_on(activity, today - ONE_DAY) or Goal(direction='')
        if not goal.is_same_as(yesterdays_goal):
            goal.save()


def simplified(name):
    """Kliky, kliky and KLIKY are one activity, and so are Úklid and Uklid."""
    without_accents = unicodedata.normalize('NFKD', name).encode('ascii', 'ignore').decode()
    return ' '.join(without_accents.lower().split())


NAME_LABELS = {
    'name_cs': _('Name in Czech'),
    'name_en': _('Name in English (optional)'),
}


def check_names_are_free(form, user, cleaned_data):
    """No other activity the user can see may have either name, in either language."""
    taken_names = {
        simplified(name): activity
        for activity in Activity.objects.visible_to(user).exclude(pk=form.instance.pk)
        for name in [activity.name_cs, activity.name_en]
        if name
    }
    for name_field in ['name_cs', 'name_en']:
        name = cleaned_data.get(name_field)
        existing_activity = taken_names.get(simplified(name)) if name else None
        if existing_activity:
            form.add_error(name_field, _('“%(name)s” already exists, just switch it on.') % {
                'name': existing_activity.name,
            })


class ActivityForm(forms.ModelForm):
    class Meta:
        model = Activity
        fields = ['name_cs', 'name_en', 'category', 'is_yes_no', 'unit', 'step', 'is_private']
        labels = {
            **NAME_LABELS,
            'is_yes_no': _('Done or not, without a number'),
            'unit': _('Unit (optional), e.g. km, min, l'),
            'step': _('Step of the − and + buttons'),
            'is_private': _('Only for me, the others won’t see it'),
        }
        widgets = {
            'step': forms.TextInput(attrs={'inputmode': 'decimal'}),
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.fields['step'].localize = True
        self.fields['step'].min_value = Decimal('0.01')

    def clean(self):
        cleaned_data = super().clean()
        check_names_are_free(self, self.user, cleaned_data)
        if cleaned_data.get('is_yes_no'):
            cleaned_data['unit'] = ''
            cleaned_data['step'] = Decimal(1)
        return cleaned_data


class ActivityNameForm(forms.ModelForm):
    """Renames the user's own activity."""

    class Meta:
        model = Activity
        fields = ['name_cs', 'name_en']
        labels = NAME_LABELS

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean(self):
        cleaned_data = super().clean()
        check_names_are_free(self, self.user, cleaned_data)
        return cleaned_data
