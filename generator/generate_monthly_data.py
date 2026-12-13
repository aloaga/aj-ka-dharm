import calendar
import json
import os
import sys
import time
from datetime import date, datetime
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

import requests

GENERATOR_DIR = os.path.dirname(os.path.abspath(__file__))
if GENERATOR_DIR not in sys.path:
    sys.path.insert(0, GENERATOR_DIR)

import generate_calendar as source

# Navamsha rate-limit protection.
MIN_REQUEST_INTERVAL_SECONDS = 2.0
MAX_ATTEMPTS = 6
BACKOFF_SECONDS = [5, 10, 20, 40, 60]
_last_navamsha_request = 0.0


def _wait_for_request_slot():
    global _last_navamsha_request
    remaining = MIN_REQUEST_INTERVAL_SECONDS - (time.monotonic() - _last_navamsha_request)
    if remaining > 0:
        time.sleep(remaining)


def _retry_delay(response, attempt):
    retry_after = response.headers.get("Retry-After") if response is not None else None
    if retry_after:
        try:
            return max(1.0, float(retry_after))
        except ValueError:
            try:
                retry_date = parsedate_to_datetime(retry_after)
                now = datetime.now(retry_date.tzinfo)
                return max(1.0, (retry_date - now).total_seconds())
            except Exception:
                pass
    return BACKOFF_SECONDS[min(attempt, len(BACKOFF_SECONDS) - 1)]


def rate_limited_api_post(endpoint, payload, api_key):
    global _last_navamsha_request
    url = f"{source.NAVAMSHA_API_URL}/{endpoint}"

    for attempt in range(MAX_ATTEMPTS):
        _wait_for_request_slot()
        _last_navamsha_request = time.monotonic()
        try:
            response = requests.post(
                url,
                headers={"X-API-Key": api_key, "Content-Type": "application/json"},
                json=payload,
                timeout=30,
            )
            if response.status_code == 429 or response.status_code in (500, 502, 503, 504):
                if attempt == MAX_ATTEMPTS - 1:
                    response.raise_for_status()
                delay = _retry_delay(response, attempt)
                print(
                    f"Navamsha HTTP {response.status_code} ({endpoint}); "
                    f"retry {attempt + 1}/{MAX_ATTEMPTS} after {delay:.0f}s."
                )
                time.sleep(delay)
                continue

            response.raise_for_status()
            data = response.json()
            if data.get("statusCode") != 200:
                raise RuntimeError("Navamsha API error: " + json.dumps(data, ensure_ascii=False))
            return data["output"]

        except requests.exceptions.RequestException as exc:
            if attempt == MAX_ATTEMPTS - 1:
                raise
            delay = BACKOFF_SECONDS[min(attempt, len(BACKOFF_SECONDS) - 1)]
            print(
                f"Temporary Navamsha error ({endpoint}): {exc}; "
                f"retry {attempt + 1}/{MAX_ATTEMPTS} after {delay}s."
            )
            time.sleep(delay)

    raise RuntimeError(f"Navamsha request failed after {MAX_ATTEMPTS} attempts: {endpoint}")


source.api_post = rate_limited_api_post


def next_month(year, month):
    return (year + 1, 1) if month == 12 else (year, month + 1)


def prepare_month(year, month, api_t, api_n, now, filename):
    first = date(year, month, 1)
    last = date(year, month, calendar.monthrange(year, month)[1])
    print(f"\nPreparing stored calendar: {year}-{month:02d}")

    panchang = source.get_tathaastu_calendar_month(year, month, api_t)
    festivals = source.get_tathaastu_festivals(year, month, api_t)
    first_hindu = source.get_tathaastu_hindu_month(first, api_t)
    last_hindu = source.get_tathaastu_hindu_month(last, api_t)

    if not first_hindu.get("purnimanta"):
        raise RuntimeError(f"No Purnimanta month returned for {first}")

    hindu_cache = {
        (year, month): {
            "names_by_date": {first.isoformat(): first_hindu, last.isoformat(): last_hindu},
            "default": first_hindu,
        }
    }
    samvat = source.get_tathaastu_samvat(first, api_t)
    month_key = (year, month)
    month_cache = {month_key: panchang}
    festival_cache = {month_key: festivals}
    samvat_cache = {month_key: samvat}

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
            "moonrise": source.extract_time(moon["rise"].get("local_datetime")) if moon.get("rise") else "",
            "moonset": source.extract_time(moon["set"].get("local_datetime")) if moon.get("set") else "",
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

    if os.environ.get("CALENDAR_YEAR") and os.environ.get("CALENDAR_MONTH"):
        current_year = int(os.environ["CALENDAR_YEAR"])
        current_month = int(os.environ["CALENDAR_MONTH"])
    else:
        current_year, current_month = now.year, now.month

    following_year, following_month = next_month(current_year, current_month)
    prepare_month(current_year, current_month, api_t, api_n, now, "calendar_month.json")
    prepare_month(following_year, following_month, api_t, api_n, now, "calendar_next_month.json")
    print("\nBoth current and next month's data are ready.")


if __name__ == "__main__":
    main()
