from decimal import Decimal

from django.utils import formats


def plain(number):
    """Drops trailing zeros without turning 50 into 5E+1: 50.00 → 50, 0.50 → 0.5."""
    number = Decimal(number)
    return number.quantize(Decimal(1)) if number == number.to_integral_value() else number.normalize()


def format_amount(number, activity):
    """12,5 km, 8 000 or 3× (days ticked off) in the active language."""
    text = formats.number_format(plain(number), force_grouping=True)
    if activity.is_yes_no:
        return f'{text}×'
    return f'{text} {activity.unit}' if activity.unit else text


def short_amount(number, activity):
    """What fits a cell of the overview: ✓, 40, 2,5 or 10,9k."""
    if activity.is_yes_no:
        return '✓'
    if number >= 1000:
        return formats.number_format(plain(round(number / 1000, 1))) + 'k'
    return formats.number_format(plain(number))
