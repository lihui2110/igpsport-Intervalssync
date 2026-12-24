from __future__ import annotations

from datetime import datetime, timezone
from xml.etree import ElementTree as ET

import pytest

from intervalssync.xoss import activity


TCX = "{http://www.garmin.com/xmlschemas/TrainingCenterDatabase/v2}"
AX = "{http://www.garmin.com/xmlschemas/ActivityExtension/v2}"


def _ms(value: datetime) -> int:
    return int(value.timestamp() * 1000)


def _workout(**overrides):
    raw = {
        "id": 1,
        "start_time": _ms(datetime(2026, 12, 24, 8, 0, tzinfo=timezone.utc)),
        "duration": 3600,
        "distance": 25000,
        "sport": 3,
        "title": "滨江骑行",
    }
    raw.update(overrides)
    return activity.normalize_workout(raw)


def _points():
    start = datetime(2026, 12, 24, 8, 0, tzinfo=timezone.utc)
    return [
        {
            "time": _ms(start),
            "lat": 30.1,
            "lng": 120.1,
            "alt": 12.5,
            "distance": 0,
            "speed": 5.5,
            "heart_rate": 140,
            "cadence": 85,
            "power": 210,
        },
        {
            "time": _ms(start.replace(minute=1)),
            "lat": 30.2,
            "lng": 120.2,
            "alt": 14.0,
            "distance": 600,
            "speed": 6.0,
            "heart_rate": 142,
            "cadence": 88,
        },
    ]


def test_normalize_official_workout_fields_and_units():
    workout = _workout()

    assert workout.workout_id == "1"
    assert workout.source_id == 1
    assert workout.title == "滨江骑行"
    assert workout.sport_code == 3
    assert workout.sport_name == "骑行"
    assert workout.start_time == datetime(
        2026, 12, 24, 8, 0, tzinfo=timezone.utc
    )
    assert workout.duration_seconds == 3600
    assert workout.distance_meters == 25000
    assert workout.external_id == "xoss_1"


def test_normalize_seconds_timestamp_and_missing_fields_stay_none():
    workout = activity.normalize_workout(
        {"id": 2, "start_time": 1796025600, "sport": 2}
    )

    assert workout.start_time is not None
    assert workout.duration_seconds is None
    assert workout.distance_meters is None
    assert workout.title == "跑步活动"
    assert workout.sport_name == "跑步"


def test_normalize_workout_list_handles_official_wrapper_and_invalid_item():
    workouts, errors = activity.normalize_workout_list(
        {
            "count": 2,
            "results": [
                {"id": 1, "start_time": 1796025600000, "sport": 3},
                {"no_id": True},
            ],
        }
    )

    assert len(workouts) == 1
    assert len(errors) == 1
    assert "缺少 id" in errors[0]


def test_normalize_stream_keeps_present_values_and_none_for_missing():
    workout = _workout()
    points = activity.normalize_stream({"points": _points()}, workout)

    assert len(points) == 2
    assert points[0].latitude == 30.1
    assert points[0].speed == 5.5
    assert points[0].heart_rate == 140
    assert points[0].cadence == 85
    assert points[0].power == 210
    assert points[1].power is None
    assert points[1].latitude == 30.2


def test_normalize_stream_converts_relative_time_and_skips_rows_without_time():
    workout = _workout()
    points = activity.normalize_stream(
        {
            "data": {
                "time": [0, 30, 60],
                "lat": [30.1, 30.2, 30.3],
                "lng": [120.1, 120.2, 120.3],
                "heart_rate": [120, 125, 130],
            }
        },
        workout,
    )

    assert len(points) == 3
    assert points[0].time == workout.start_time
    assert points[2].time == workout.start_time.replace(
        minute=1
    )
    assert points[0].power is None


def test_build_tcx_preserves_gps_sensors_and_omits_missing_power():
    workout = _workout()
    workout.stream = activity.normalize_stream({"points": _points()}, workout)

    data = activity.build_tcx(workout)
    root = ET.fromstring(data)

    assert root.tag == f"{TCX}TrainingCenterDatabase"
    activity_element = root.find(f"{TCX}Activities/{TCX}Activity")
    assert activity_element.attrib["Sport"] == "Biking"
    trackpoints = activity_element.findall(f".//{TCX}Trackpoint")
    assert len(trackpoints) == 2
    first = trackpoints[0]
    assert first.find(f"{TCX}Position/{TCX}LatitudeDegrees").text == "30.1000000"
    assert first.find(f"{TCX}AltitudeMeters").text == "12.5"
    assert first.find(f"{TCX}HeartRateBpm/{TCX}Value").text == "140"
    assert first.find(f"{TCX}Cadence").text == "85"
    assert first.find(f".//{AX}Watts").text == "210"
    assert first.find(f".//{AX}Speed").text == "5.5"
    # Second point had no power: the element must be absent, not zero.
    assert len(trackpoints[1].findall(f".//{AX}Watts")) == 0
    assert activity_element.find(f"{TCX}Notes").text.startswith("XOSS workout 1")


def test_build_tcx_uses_last_raw_distance_when_summary_distance_missing():
    workout = _workout(distance=None)
    workout.stream = activity.normalize_stream({"points": _points()}, workout)

    data = activity.build_tcx(workout)
    root = ET.fromstring(data)
    lap = root.find(f"{TCX}Activities/{TCX}Activity/{TCX}Lap")
    assert lap.find(f"{TCX}DistanceMeters").text == "600"


def test_build_tcx_rejects_missing_track_data():
    workout = _workout(distance=None)
    points = _points()
    for point in points:
        point.pop("distance")
    workout.stream = activity.normalize_stream({"points": points}, workout)

    with pytest.raises(activity.XossActivityError, match="距离"):
        activity.build_tcx(workout)

    empty = _workout()
    with pytest.raises(activity.XossActivityError, match="轨迹点"):
        activity.build_tcx(empty)


def test_time_window_overlap_rule():
    first = datetime(2026, 12, 24, 8, 0, tzinfo=timezone.utc)
    later = first.replace(minute=8)

    assert activity.windows_overlap(first, 1800, first, 1800) is True
    assert activity.windows_overlap(first, 1800, later, 1800) is True
    assert activity.windows_overlap(first, 0, first.replace(minute=6), 0) is False
    assert activity.windows_overlap(
        first, 1800, first.replace(day=25), 1800
    ) is False


def test_merge_workout_prefers_detail_but_keeps_list_fallbacks():
    base = _workout(title="列表标题")
    detail = activity.normalize_workout(
        {"id": 1, "distance": 26000, "title": "详情标题"}
    )

    merged = activity.merge_workouts(base, detail)

    assert merged.title == "详情标题"
    assert merged.distance_meters == 26000
    assert merged.duration_seconds == 3600
    assert merged.start_time == base.start_time


def test_find_file_url_ignores_thumbnail_and_accepts_activity_files():
    payload = {
        "thumbnail": {"url": "https://cdn.example.com/thumb.jpg"},
        "file_url": "https://cdn.example.com/activity.fit",
    }
    assert activity.find_file_url(payload) == "https://cdn.example.com/activity.fit"
    assert activity.find_file_url(
        {"thumbnail": {"url": "https://cdn.example.com/thumb.jpg"}}
    ) is None
