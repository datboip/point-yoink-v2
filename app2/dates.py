# SPDX-License-Identifier: AGPL-3.0-or-later
"""Dates as the window shows them: day, month and year in the order the system's locale uses, months by their English
short name like the rest of the window. Folder and file names do not come from here."""
from datetime import datetime
import re

MONTHS = "January February March April May June July August September October November December".split()
DAYS = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()


def _formats():
    """The system's short date and time formats, without quoted words; ("", "") for no preference (the plain C locale)."""
    try:
        from PySide6.QtCore import QLocale
        loc = QLocale.system()
        if loc.language() == QLocale.Language.C: return "", ""
        return tuple(re.sub(r"'[^']*'", "", f(QLocale.FormatType.ShortFormat)) for f in (loc.dateFormat, loc.timeFormat))
    except ImportError: return "", ""


def order():
    """"mdy", "dmy" or "ymd"."""
    f = _formats()[0]; y, m, d = f.find("y"), f.find("M"), f.find("d")
    if min(y, m, d) < 0: return "mdy"
    return "ymd" if y < m else "dmy" if d < m else "mdy"


def day(t, year=True):
    """"Sep 10, 2026", "10 Sep 2026" or "2026-09-10"; without the year "Sep 10" or "10 Sep"."""
    how = order(); month = MONTHS[t.month - 1][:3]
    if how == "ymd" and year: return "%04d-%02d-%02d" % (t.year, t.month, t.day)
    if how == "dmy": return "%d %s" % (t.day, month) + (" %d" % t.year if year else "")
    return "%s %d" % (month, t.day) + (", %d" % t.year if year else "")


def clock(t, seconds=False):
    """"10:29 PM", or "22:29" where the system shows 24 hours."""
    f = _formats()[1]; rest = t.strftime(":%M:%S" if seconds else ":%M")
    if f and "a" not in f.lower(): return "%02d" % t.hour + rest
    return "%d" % (t.hour % 12 or 12) + rest + (" AM" if t.hour < 12 else " PM")


def day_clock(t, year=False, seconds=False): return day(t, year) + ", " + clock(t, seconds)


def short(t):
    """With the time this year, with the year before that."""
    return day_clock(t) if t.year == datetime.now().year else day(t)


def full(t):
    """Everything, for a tooltip: "Thursday, September 10, 2026, 10:29:05 PM"."""
    how = order(); month = MONTHS[t.month - 1]
    d = day(t) if how == "ymd" else "%d %s %d" % (t.day, month, t.year) if how == "dmy" else "%s %d, %d" % (month, t.day, t.year)
    return "%s, %s, %s" % (DAYS[t.weekday()], d, clock(t, True))


def iso_day(text):
    """The day of a saved ISO time; the text itself when it is not one."""
    try: return day(datetime.fromisoformat(str(text)[:10]))
    except ValueError: return str(text)[:10]
