"""Public-holiday calendars a league can follow for May Follow Clues. No database or HTTP code lives here."""

from functools import lru_cache

import holidays

DEFAULT_CALENDAR = "AU-NSW"

# Code: (label, country, subdivision). The frontend reads this list from GET /leagues/options.
CALENDARS = {
    "AU-NSW": ("New South Wales", "AU", "NSW"),
    "AU-ACT": ("Australian Capital Territory", "AU", "ACT"),
    "AU-NT": ("Northern Territory", "AU", "NT"),
    "AU-QLD": ("Queensland", "AU", "QLD"),
    "AU-SA": ("South Australia", "AU", "SA"),
    "AU-TAS": ("Tasmania", "AU", "TAS"),
    "AU-VIC": ("Victoria", "AU", "VIC"),
    "AU-WA": ("Western Australia", "AU", "WA"),
    "NZ": ("New Zealand", "NZ", None),
    "GB-ENG": ("England", "GB", "ENG"),
    "GB-SCT": ("Scotland", "GB", "SCT"),
    "GB-WLS": ("Wales", "GB", "WLS"),
    "GB-NIR": ("Northern Ireland", "GB", "NIR"),
    "IE": ("Ireland", "IE", None),
    "US": ("United States (federal)", "US", None),
}


@lru_cache(maxsize=64)
def _calendar(code, year):
    _, country, subdivision = CALENDARS[code]
    return holidays.country_holidays(country, subdiv=subdivision, years=year)


def holiday_name(day, code):
    return _calendar(code, day.year).get(day)


def is_weekend_or_public_holiday(day, code):
    return day.weekday() >= 5 or holiday_name(day, code) is not None
