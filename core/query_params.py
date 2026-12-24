"""Shared validation for filter query parameters (S-03)."""

from django.utils.dateparse import parse_date
from rest_framework.exceptions import ValidationError


def parse_date_param(value, name):
    """Return a date for a YYYY-MM-DD query value, or None when empty."""
    if value in (None, ""):
        return None
    try:
        parsed = parse_date(str(value))
    except ValueError:
        parsed = None
    if parsed is None:
        raise ValidationError({name: ["Enter a valid date (YYYY-MM-DD)."]})
    return parsed


def parse_int_param(value, name, *, min_value=1):
    """Return a whole number query value, or None when empty."""
    if value in (None, ""):
        return None
    try:
        parsed = int(str(value))
    except (TypeError, ValueError):
        raise ValidationError({name: ["Enter a whole number."]}) from None
    if parsed < min_value:
        raise ValidationError({name: [f"Enter a whole number of {min_value} or more."]})
    return parsed


def date_range_params(params):
    """Validate date_from and date_to together and return (from, to)."""
    date_from = parse_date_param(params.get("date_from"), "date_from")
    date_to = parse_date_param(params.get("date_to"), "date_to")
    if date_from and date_to and date_from > date_to:
        raise ValidationError({"date_to": ["End date must be on or after the start date."]})
    return date_from, date_to
