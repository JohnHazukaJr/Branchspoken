"""Checks shared by the forms."""

from datetime import date

# the oldest year the timeline, map and stories take, and the oldest birth year on a tree
EARLIEST_YEAR = 1000
EARLIEST_BIRTH = 1500
# someone signing up for themselves
EARLIEST_SIGN_UP = 1900


def year(value, earliest=EARLIEST_YEAR):
    """A four-digit year from a form, no later than this one, or None if it isn't one."""
    value = str(value or "").strip()
    if value.isdigit() and earliest <= int(value) <= date.today().year:
        return int(value)
    return None
