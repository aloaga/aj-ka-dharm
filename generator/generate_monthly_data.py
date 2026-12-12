import calendar
import json
import os
import sys
from datetime import date, datetime
from zoneinfo import ZoneInfo

# Ensure this script can import generate_calendar.py from the same folder.
GENERATOR_DIR = os.path.dirname(os.path.abspath(__file__))
if GENERATOR_DIR not in sys.path:
    sys.path.insert(0, GENERATOR_DIR)

import generate_calendar as source


def main():
    api_t = os.environ["TATHAASTU_API_KEY"]
    api_n = os.environ["NAVAMSHA_API_KEY"]

    now = datetime.now(ZoneInfo(source.TIMEZONE_NAME))

    # On the 25th or later, prepare next month.
    # Manual runs can override with CALENDAR_YEAR / CALENDAR_MONTH.
    if os.environ.get("CALENDAR_YEAR") and os.environ.get("CALENDAR_MONTH"):
        year = int(os.environ["CALENDAR_YEAR"])
        month = int(os.environ["CALENDAR_MONTH"])
    else:
        year, month = now.year, now.month
        if now.day >= 25:
            if month == 12:
                year += 1
                month = 1
            else:
                month += 1

    first = date(year, month, 1)
    last = date(year, month, calendar.monthrange(year, month)[1])

    print(f"Preparing stored calendar: {year}-{month:02d}")

    # Fetch each monthly dataset once.
    panchang = source.get_tathaastu_calendar_month(year, month, api_t)
    festivals = source.get_tathaastu_festivals(year, month, api_t)

    first_hindu = source.get_tathaastu_hindu_month(first, api_t)
    last_hindu = source.get_tathaastu_hindu_month(last, api_t)

    if not first_hindu["purnimanta"]:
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

    # Fetch daily astronomical timings once, now—not every day.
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

    # Build the complete month using the same data structure as today.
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

    filename = "calendar_month.json"
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"Saved {filename} with {len(output['days'])} daily records.")


if __name__ == "__main__":
    main()
