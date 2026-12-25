"""Bikram Sambat date helper (FR-72). Uses the nepali-datetime calendar table."""

from nepali_datetime import date as NepaliDate


def ad_to_bs(ad_date):
    """Return BS values for an AD date, or None when outside the calendar range."""
    try:
        bs = NepaliDate.from_datetime_date(ad_date)
    except (ValueError, TypeError):
        return None
    return {
        "bs": bs.isoformat(),
        "bs_year": bs.year,
        "bs_month": bs.month,
        "bs_day": bs.day,
    }
