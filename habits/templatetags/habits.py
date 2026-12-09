from django import template
from django.utils.formats import number_format

from habits.amounts import format_amount, plain

register = template.Library()


@register.filter
def amount(number, activity):
    """A number the way the activity counts it: 5 km, 3×."""
    return format_amount(number, activity)


@register.filter
def number(value):
    """A number without trailing zeros, the way the language writes it: 2,5 or 1 000."""
    return number_format(plain(value), force_grouping=True)


@register.filter
def input_number(value):
    """A number for an input: 57,5 in Czech, without thousands separators; empty for none."""
    return number_format(plain(value)) if value is not None else ''
