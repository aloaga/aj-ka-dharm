import calendar
import json
import os
import sys
from datetime import date, datetime
from zoneinfo import ZoneInfo

# Import the existing calendar engine from this same folder.
GENERATOR_DIR = os.path.dirname(os.path.abspath(__file__))
if GENERATOR_DIR not in sys.path:
    sys.path.insert(0, GENERATOR_DIR)

import generate_calendar as source


def next_month(year, month):
    if month == 12:
        return year + 1, 1
    return year, month + 1


def prepare_month(year, month, api_t, api_n, now, filename):
    first = date(year, month, 1)
    last = date(year, month, calendar.monthrange(year, month)[1])

    print(f"\nPreparing stored calendar: {year}-{month:02d}")

    # One monthly Panchang request and one monthly festival request.
    panchang = source.get_tathaastu_calendar_month(year, month, api_t)
    festivals = source.get_tathaastu_festivals(year, month, api_t)

    # Hindu month can change during a Gregorian month, so preserve
    # the first- and last-day values as the original engine expects.
    first_hindu = source.get_tathaastu_hindu_month(first, api_t)
    last_hindu = source.get_tathaastu_hindu_month(last, api_t)

    if not first_hindu.get("purnimanta"):
        raise RuntimeError(f"No Purnimanta month returned for {first}")

    hindu_cache = {
        (year, month): {
            "names_by_date": {
                first.isoformat(): first_hindu,
                last.isoformat(): last_hindu,
            },
            "default": first_hindu,
        }
    }

    samvat = source.get_tathaastu_samvat(first, api_t)

    month_key = (year, month)
    month_cache = {month_key: panchang}
    festival_cache = {month_key: festivals}
    samvat_cache = {month_key: samvat}

    # Fetch and store the astronomical timings for every date.
    astronomical_cache = {}
    for day_number in range(1, last.day + 1):
        day = date(year, month, day_number)
        key = day.isoformat()
        print(f"Fetching sunrise/sunset/moon times: {key}")

        sun = source.get_sun_times(day, api_n)
        moon = source.get_moon_times(day, api_n)

        astronomical_cache[key] = {
            "sunrise": source.extract_time(sun["rise"]["local_datetime"]),
            "sunset": source.extract_time(sun["set"]["local_datetime"]),
            "moonrise": (
                source.extract_time(moon["rise"].get("local_datetime"))
                if moon.get("rise") else ""
            ),
            "moonset": (
                source.extract_time(moon["set"].get("local_datetime"))
                if moon.get("set") else ""
            ),
        }

    output = source.build_calendar_output(
        calendar_date=first,
        highlighted_date=first,
        navamsha_api_key=api_n,
        month_cache=month_cache,
        festivals_cache=festival_cache,
        hindu_month_cache=hindu_cache,
        samvat_cache=samvat_cache,
        astronomical_cache=astronomical_cache,
        now=now,
    )

    with open(filename, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"Saved {filename}: {len(output['days'])} daily records.")
    return output


def main():
    api_t = os.environ["TATHAASTU_API_KEY"]
    api_n = os.environ["NAVAMSHA_API_KEY"]
    now = datetime.now(ZoneInfo(source.TIMEZONE_NAME))

    # Manual overrides let you prepare a chosen month for testing.
    if os.environ.get("CALENDAR_YEAR") and os.environ.get("CALENDAR_MONTH"):
        current_year = int(os.environ["CALENDAR_YEAR"])
        current_month = int(os.environ["CALENDAR_MONTH"])
    else:
        current_year, current_month = now.year, now.month

    following_year, following_month = next_month(current_year, current_month)

    prepare_month(
        current_year, current_month, api_t, api_n, now,
        "calendar_month.json",
    )
    prepare_month(
        following_year, following_month, api_t, api_n, now,
        "calendar_next_month.json",
    )

    print("\nBoth current and next month's data are ready.")


if __name__ == "__main__":
    main()
