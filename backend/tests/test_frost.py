from datetime import date, datetime, timedelta

from pala.frost import HIGH, LOW, MODERATE, NO_DATA, HourReading, assess
from pala.messages import render, spoken_time
from pala.open_meteo import parse_hourly
from pala.villages import AREAS_BY_ID

NIGHT = date(2026, 1, 10)


def make_night(temps, cloud=10.0, wind=3.0, dew=-2.0, start_hour=18):
    """One reading per hour from 18:00 on NIGHT."""
    start = datetime(2026, 1, 10, start_hour)
    return [
        HourReading(start + timedelta(hours=i), t, dew, wind, cloud)
        for i, t in enumerate(temps)
    ]


COLD_CLEAR_CALM = [8, 7, 6, 5, 4, 3, 2.5, 2, 1.5, 1, 0.8, 0.5, 0.7, 1.5, 3]  # 18:00 -> 08:00


def test_clear_calm_cold_night_is_high():
    a = assess(make_night(COLD_CLEAR_CALM), NIGHT)
    assert a.level == HIGH
    assert a.min_temp_c == 0.5
    assert a.min_temp_time == "05:00"
    assert "clear_and_calm_hours" in a.reasons
    assert "dry_air" in a.reasons


def test_irrigate_by_is_three_hours_before_first_frost_hour_clamped_to_evening():
    a = assess(make_night(COLD_CLEAR_CALM), NIGHT)
    # First frost-prone hour is 22:00 (4 C, clear, calm) -> 19:00.
    assert a.frost_hours[0] == "22:00"
    assert a.irrigate_by == "19:00"


def test_irrigate_by_never_later_than_9pm():
    temps = [9, 9, 9, 8, 8, 7, 6, 5, 4, 3, 2, 1, 1, 2, 4]  # frost starts at 02:00
    a = assess(make_night(temps), NIGHT)
    assert a.level == HIGH
    assert a.irrigate_by == "21:00"


def test_cloudy_night_is_not_high():
    a = assess(make_night(COLD_CLEAR_CALM, cloud=90.0), NIGHT)
    # Air still reaches 0.5 C, so it is flagged MODERATE, but cloud keeps it off HIGH.
    assert a.level == MODERATE
    assert "cloud_cover_protects" in a.reasons
    assert a.frost_hours == []


def test_windy_mild_night_is_low():
    temps = [12, 11, 10, 10, 9, 9, 8, 8, 7, 7, 7, 6, 6, 7, 8]
    a = assess(make_night(temps, wind=15.0), NIGHT)
    assert a.level == LOW
    assert a.irrigate_by is None
    assert "wind_protects" in a.reasons


def test_cold_but_not_freezing_clear_night_is_moderate():
    temps = [9, 8, 7, 6, 5, 4.5, 4, 3.5, 3, 3, 3, 3.2, 3.5, 4, 5]
    a = assess(make_night(temps), NIGHT)
    assert a.level == MODERATE
    assert a.irrigate_by is not None


def test_stale_forecast_gives_no_advice():
    fetched = datetime(2026, 1, 10, 6, 0)
    a = assess(make_night(COLD_CLEAR_CALM), NIGHT, fetched_at=fetched, now=fetched + timedelta(hours=7))
    assert a.level == NO_DATA
    assert a.reasons == ["stale_forecast"]


def test_missing_hours_give_no_advice():
    a = assess(make_night(COLD_CLEAR_CALM[:5]), NIGHT)
    assert a.level == NO_DATA


def test_readings_outside_the_night_are_ignored():
    afternoon = make_night([-5, -5, -5], start_hour=12)  # 12:00-14:00, not part of the night
    a = assess(afternoon + make_night([12] * 15), NIGHT)
    assert a.level == LOW
    assert a.min_temp_c == 12


def test_spoken_time():
    assert spoken_time("21:00", "hi") == "रात 9 बजे"
    assert spoken_time("05:00", "hi") == "सुबह 5 बजे"
    assert spoken_time("19:00", "pa") == "ਸ਼ਾਮ 7 ਵਜੇ"
    assert spoken_time("02:30", "en") == "2:30 AM"
    assert spoken_time(None, "hi") == ""


def test_render_hindi_high_alert_uses_rule_numbers():
    a = assess(make_night(COLD_CLEAR_CALM), NIGHT)
    text = render(a, AREAS_BY_ID["agra"], "hi")
    assert "आगरा" in text
    assert "लगभग 0 डिग्री" in text  # round(0.5) == 0
    assert "शाम 7 बजे" in text


def test_render_punjabi_and_english():
    a = assess(make_night(COLD_CLEAR_CALM), NIGHT)
    assert "ਜਲੰਧਰ" in render(a, AREAS_BY_ID["jalandhar"], "pa")
    assert render(a, AREAS_BY_ID["jalandhar"], "en").startswith("Frost warning")


def test_parse_open_meteo_payload():
    payload = {
        "hourly": {
            "time": ["2026-01-10T18:00", "2026-01-10T19:00"],
            "temperature_2m": [5.1, None],
            "dew_point_2m": [1.0, 0.5],
            "wind_speed_10m": [3.2, 2.0],
            "cloud_cover": [0, 5],
        }
    }
    readings = parse_hourly(payload)
    assert len(readings) == 2
    assert readings[0].temp_c == 5.1
    assert not readings[1].complete()
