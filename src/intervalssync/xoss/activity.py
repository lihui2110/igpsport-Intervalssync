"""Normalize official XOSS MCP workouts/track points and build TCX files.

Only values actually present in the official response are kept. Missing
sensor channels stay ``None``; we never turn a missing heart-rate/cadence/
power channel into zero. The official XOSS annual-review reference also notes
that the MCP does not expose power/VO2max/training-load fields, so those are
included only if a future official response actually carries them.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import urlparse
from typing import Any
from xml.etree import ElementTree as ET

TCX_NS = "http://www.garmin.com/xmlschemas/TrainingCenterDatabase/v2"
AX_NS = "http://www.garmin.com/xmlschemas/ActivityExtension/v2"

SPORT_NAMES = {
    0: "其他",
    1: "徒步",
    2: "跑步",
    3: "骑行",
    4: "徒步",
    5: "游泳",
    7: "其他",
    8: "室内训练",
}
_SPORT_STRING_CODES = {
    "cycling": 3,
    "biking": 3,
    "bike": 3,
    "ride": 3,
    "骑行": 3,
    "running": 2,
    "run": 2,
    "跑步": 2,
    "hiking": 1,
    "hike": 1,
    "walk": 1,
    "徒步": 1,
    "swimming": 5,
    "swim": 5,
    "游泳": 5,
    "indoor": 8,
    "indoor_training": 8,
    "indoor training": 8,
    "室内训练": 8,
}


class XossActivityError(ValueError):
    """A workout/stream cannot be turned into a faithful activity file."""


@dataclass
class XossTrackPoint:
    time: datetime
    latitude: float | None = None
    longitude: float | None = None
    altitude: float | None = None
    distance: float | None = None
    speed: float | None = None
    heart_rate: float | None = None
    cadence: float | None = None
    power: float | None = None

    def has_sensor_or_gps(self) -> bool:
        return any(
            value is not None
            for value in (
                self.latitude,
                self.longitude,
                self.altitude,
                self.distance,
                self.speed,
                self.heart_rate,
                self.cadence,
                self.power,
            )
        )


@dataclass
class XossWorkout:
    workout_id: str
    source_id: Any
    title: str
    sport_code: int | None
    sport_name: str
    start_time: datetime | None = None
    end_time: datetime | None = None
    duration_seconds: float | None = None
    distance_meters: float | None = None
    calories: float | None = None
    raw_file_url: str | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False)
    stream: list[XossTrackPoint] = field(default_factory=list, repr=False)

    @property
    def external_id(self) -> str:
        return f"xoss_{self.workout_id}"

    @property
    def has_stream(self) -> bool:
        return bool(self.stream)

    @property
    def has_meaningful_stream(self) -> bool:
        return any(point.has_sensor_or_gps() for point in self.stream)


def _first(raw: dict[str, Any], keys: tuple[str, ...]) -> Any:
    for key in keys:
        if key in raw and raw[key] is not None:
            return raw[key]
    return None


def _num(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        result = float(value)
        return result if math.isfinite(result) else None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            result = float(text)
        except ValueError:
            return None
        return result if math.isfinite(result) else None
    return None


def _positive_num(value: Any) -> float | None:
    number = _num(value)
    if number is None or number <= 0:
        return None
    return number


def _parse_duration(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if float(value) >= 0 else None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if ":" in text:
            parts = text.split(":")
            try:
                numbers = [float(part) for part in parts]
            except ValueError:
                return None
            if len(numbers) == 2:
                return numbers[0] * 60 + numbers[1]
            if len(numbers) == 3:
                return numbers[0] * 3600 + numbers[1] * 60 + numbers[2]
            return None
        upper = text.upper()
        if upper.startswith("PT"):
            # ISO 8601 duration, e.g. PT1H2M3S.
            import re

            match = re.fullmatch(
                r"PT(?:(\d+(?:\.\d+)?)H)?(?:(\d+(?:\.\d+)?)M)?(?:(\d+(?:\.\d+)?)S)?",
                upper,
            )
            if match:
                hours, minutes, seconds = (
                    float(part) if part else 0.0 for part in match.groups()
                )
                return hours * 3600 + minutes * 60 + seconds
        number = _num(text)
        return number if number is not None and number >= 0 else None
    return None


def _parse_timestamp(value: Any, *, naive_local: bool = True) -> datetime | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        if number <= 0:
            return None
        if number > 10_000_000_000:
            number /= 1000
        elif number > 1_000_000_000:
            pass
        else:
            # A small value is an elapsed offset, not an absolute timestamp.
            return None
        try:
            return datetime.fromtimestamp(number, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            parsed = None
        if parsed is not None:
            if parsed.tzinfo is None:
                parsed = parsed.replace(
                    tzinfo=timezone.utc if not naive_local else None
                )
                if parsed.tzinfo is None:
                    parsed = parsed.astimezone()
            return parsed.astimezone(timezone.utc)
        # Some APIs use a space-separated local timestamp.
        for fmt in (
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d %H:%M",
            "%Y/%m/%d %H:%M:%S",
        ):
            try:
                parsed = datetime.strptime(text, fmt)
            except ValueError:
                continue
            if naive_local:
                parsed = parsed.astimezone()
            else:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc)
    return None


def _sport(value: Any) -> tuple[int | None, str]:
    if value is None:
        return None, "其他"
    number = _num(value)
    if number is not None and number == int(number):
        code = int(number)
        return code, SPORT_NAMES.get(code, f"其他({code})")
    text = str(value).strip()
    code = _SPORT_STRING_CODES.get(text.lower())
    if code is not None:
        return code, SPORT_NAMES[code]
    return None, text or "其他"


def _file_url(value: Any) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    if isinstance(value, dict):
        for key in ("url", "href", "download_url", "downloadUrl", "file_url"):
            candidate = value.get(key)
            if isinstance(candidate, str) and candidate.strip():
                return candidate.strip()
    return None


def normalize_workout(raw: Any) -> XossWorkout:
    if not isinstance(raw, dict):
        raise XossActivityError("行者活动记录不是对象。")
    for wrapper in ("workout", "result", "data"):
        nested = raw.get(wrapper)
        if isinstance(nested, dict) and not _first(
            raw, ("id", "workout_id", "workoutId", "uuid", "activity_id")
        ):
            raw = nested
            break
    source_id = _first(
        raw,
        ("id", "workout_id", "workoutId", "activity_id", "uuid"),
    )
    if source_id is None or (isinstance(source_id, str) and not source_id.strip()):
        raise XossActivityError("行者活动缺少 id。")
    workout_id = str(source_id).strip()
    start_time = _parse_timestamp(
        _first(
            raw,
            (
                "start_time",
                "startTime",
                "start_timestamp",
                "startTimestamp",
                "start",
                "begin_time",
                "date",
                "created_at",
            ),
        )
    )
    end_time = _parse_timestamp(
        _first(raw, ("end_time", "endTime", "end_timestamp", "endTimestamp", "end"))
    )
    duration = _parse_duration(
        _first(
            raw,
            (
                "duration",
                "duration_seconds",
                "durationSeconds",
                "elapsed_time",
                "elapsedTime",
                "moving_time",
            ),
        )
    )
    if duration is None and start_time is not None and end_time is not None:
        duration = max(0.0, (end_time - start_time).total_seconds())
    distance = _num(
        _first(
            raw,
            (
                "distance",
                "distance_m",
                "distanceMeters",
                "total_distance",
                "totalDistance",
            ),
        )
    )
    if distance is None:
        km = _num(
            _first(raw, ("distance_km", "distanceKm", "total_distance_km"))
        )
        if km is not None:
            distance = km * 1000
    sport_value = _first(
        raw,
        (
            "sport",
            "sport_type",
            "sportType",
            "activity_type",
            "activityType",
            "type",
            "sportName",
        ),
    )
    sport_code, sport_name = _sport(sport_value)
    title = _first(raw, ("title", "name", "workout_name", "workoutName"))
    title_text = str(title).strip() if title is not None else ""
    if not title_text:
        title_text = f"{sport_name}活动"
    raw_file_url = _file_url(
        _first(
            raw,
            (
                "fit_url",
                "fitUrl",
                "file_url",
                "fileUrl",
                "download_url",
                "downloadUrl",
                "raw_url",
                "rawUrl",
                "activity_file",
                "activityFile",
            ),
        )
    )
    return XossWorkout(
        workout_id=workout_id,
        source_id=source_id,
        title=title_text,
        sport_code=sport_code,
        sport_name=sport_name,
        start_time=start_time,
        end_time=end_time,
        duration_seconds=duration,
        distance_meters=distance,
        calories=_num(_first(raw, ("calories", "calorie", "kcal"))),
        raw_file_url=raw_file_url,
        raw=raw,
    )


def _workout_list(payload: Any) -> list[Any]:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("results", "records", "workouts", "items", "data"):
            value = payload.get(key)
            if isinstance(value, list):
                return value
            if isinstance(value, dict):
                nested = _workout_list(value)
                if nested:
                    return nested
    return []


def normalize_workout_list(payload: Any) -> tuple[list[XossWorkout], list[str]]:
    workouts: list[XossWorkout] = []
    errors: list[str] = []
    for item in _workout_list(payload):
        try:
            workouts.append(normalize_workout(item))
        except (XossActivityError, ValueError, TypeError) as exc:
            errors.append(str(exc))
    return workouts, errors


def _stream_rows(payload: Any) -> tuple[list[Any], list[str]]:
    """Return rows plus optional column names from an MCP stream payload."""

    if isinstance(payload, list):
        return payload, []
    if not isinstance(payload, dict):
        return [], []
    # A wrapper may be nested ({"data": {"points": [...]}}).
    for key in (
        "points",
        "track",
        "trackpoints",
        "trackPoints",
        "stream",
        "samples",
        "results",
        "data",
        "workout_stream",
    ):
        value = payload.get(key)
        if isinstance(value, list):
            columns = _columns(payload)
            return value, columns
        if isinstance(value, dict):
            rows, columns = _stream_rows(value)
            if rows:
                return rows, columns
    # Columnar response: {"time": [...], "lat": [...], ...}
    list_values = {
        key: value
        for key, value in payload.items()
        if isinstance(value, list)
    }
    if list_values:
        length = max(len(value) for value in list_values.values())
        if length > 0 and all(len(value) == length for value in list_values.values()):
            rows = [
                {key: value[index] for key, value in list_values.items()}
                for index in range(length)
            ]
            return rows, []
    return [], []


def _columns(payload: dict[str, Any]) -> list[str]:
    for key in ("fields", "columns", "headers", "keys"):
        value = payload.get(key)
        if isinstance(value, list) and all(isinstance(item, str) for item in value):
            return [str(item) for item in value]
    return []


def _row_dict(row: Any, columns: list[str]) -> dict[str, Any] | None:
    if isinstance(row, dict):
        return row
    if isinstance(row, (list, tuple)) and columns:
        return {
            column: value
            for column, value in zip(columns, row)
        }
    return None


def _offset_seconds(value: Any) -> float | None:
    number = _num(value)
    if number is None or number < 0:
        return None
    return number


def _speed_mps(row: dict[str, Any]) -> float | None:
    for key in ("speed_mps", "speed_ms", "speedMps"):
        value = _num(row.get(key))
        if value is not None:
            return value
    for key in ("speed_kmh", "speedKph", "speedKph"):
        value = _num(row.get(key))
        if value is not None:
            return value / 3.6
    # FIT/TCX streams conventionally use m/s for a bare "speed" field.
    return _num(row.get("speed"))


def _lat_lng(row: dict[str, Any]) -> tuple[float | None, float | None]:
    lat = _num(
        _first(row, ("lat", "latitude", "latitude_deg", "latitudeDeg", "y"))
    )
    lng = _num(
        _first(
            row,
            (
                "lng",
                "lon",
                "longitude",
                "longitude_deg",
                "longitudeDeg",
                "x",
            ),
        )
    )
    if lat is None or lng is None:
        return None, None
    return lat, lng


def normalize_stream(
    payload: Any,
    workout: XossWorkout,
) -> list[XossTrackPoint]:
    rows, columns = _stream_rows(payload)
    points: list[XossTrackPoint] = []
    for row in rows:
        data = _row_dict(row, columns)
        if data is None:
            continue
        raw_time = _first(
            data,
            ("time", "timestamp", "ts", "t", "date", "datetime"),
        )
        absolute = _parse_timestamp(raw_time)
        elapsed = None
        if absolute is None:
            # Some streams send an offset in the "time" field. A small numeric
            # value is relative to the workout start; ISO strings are not.
            elapsed = _offset_seconds(raw_time)
        if absolute is None and elapsed is None:
            elapsed = _offset_seconds(
                _first(
                    data,
                    (
                        "elapsed_time",
                        "elapsed",
                        "elapsed_seconds",
                        "offset",
                        "seconds",
                    ),
                )
            )
        if (
            absolute is None
            and elapsed is not None
            and workout.start_time is not None
        ):
            absolute = workout.start_time + _timedelta_seconds(elapsed)
        if absolute is None:
            continue
        lat, lng = _lat_lng(data)
        points.append(
            XossTrackPoint(
                time=absolute,
                latitude=lat,
                longitude=lng,
                altitude=_num(
                    _first(data, ("alt", "altitude", "elevation", "ele", "height"))
                ),
                distance=_num(
                    _first(data, ("distance", "dist", "distance_m", "distanceMeters"))
                ),
                speed=_speed_mps(data),
                heart_rate=_num(
                    _first(
                        data,
                        (
                            "heart_rate",
                            "heartrate",
                            "heartRate",
                            "hr",
                            "heart_rate_bpm",
                            "heartRateBpm",
                        ),
                    )
                ),
                cadence=_num(
                    _first(data, ("cadence", "cad", "cadence_rpm", "cadenceRpm"))
                ),
                power=_num(
                    _first(data, ("power", "watts", "power_w", "powerWatts"))
                ),
            )
        )
    points.sort(key=lambda point: point.time)
    return points


def _timedelta_seconds(seconds: float):
    from datetime import timedelta

    return timedelta(seconds=seconds)


def _iso_utc(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.astimezone()
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _tcx_sport(workout: XossWorkout) -> str:
    if workout.sport_code == 3:
        return "Biking"
    if workout.sport_code == 2:
        return "Running"
    return "Other"


def _effective_times(
    workout: XossWorkout,
) -> tuple[datetime | None, datetime | None, float | None]:
    start = workout.start_time
    end = workout.end_time
    if start is None and workout.stream:
        start = min(point.time for point in workout.stream)
    if end is None and workout.stream:
        end = max(point.time for point in workout.stream)
    duration = workout.duration_seconds
    if duration is None and start is not None and end is not None:
        duration = max(0.0, (end - start).total_seconds())
    return start, end, duration


def _effective_distance(workout: XossWorkout) -> float | None:
    if workout.distance_meters is not None:
        return workout.distance_meters
    distances = [
        point.distance for point in workout.stream if point.distance is not None
    ]
    if distances:
        return distances[-1]
    return None


def build_tcx(workout: XossWorkout) -> bytes:
    """Build a TCX 2.0 file from the available official stream data.

    Raises XossActivityError rather than inventing a duration/distance or an
    empty activity when the official response lacks the required data.
    """

    if not workout.stream or not workout.has_meaningful_stream:
        raise XossActivityError("行者官方接口未返回可用的轨迹点或传感器数据。")
    start, _end, duration = _effective_times(workout)
    if start is None:
        raise XossActivityError("行者活动缺少开始时间。")
    if duration is None or duration <= 0:
        raise XossActivityError("行者活动缺少可用时长。")
    distance = _effective_distance(workout)
    if distance is None:
        raise XossActivityError("行者活动缺少可用距离。")

    ET.register_namespace("", TCX_NS)
    ET.register_namespace("ax", AX_NS)

    def sub(parent: ET.Element, tag: str, text: str | None = None) -> ET.Element:
        element = ET.SubElement(parent, f"{{{TCX_NS}}}{tag}")
        if text is not None:
            element.text = text
        return element

    root = ET.Element(f"{{{TCX_NS}}}TrainingCenterDatabase")
    activities = sub(root, "Activities")
    activity = ET.SubElement(
        activities,
        f"{{{TCX_NS}}}Activity",
        {"Sport": _tcx_sport(workout)},
    )
    sub(activity, "Id", _iso_utc(start))
    lap = ET.SubElement(
        activity,
        f"{{{TCX_NS}}}Lap",
        {"StartTime": _iso_utc(start)},
    )
    sub(lap, "TotalTimeSeconds", f"{duration:.3f}".rstrip("0").rstrip("."))
    sub(lap, "DistanceMeters", f"{distance:.3f}".rstrip("0").rstrip("."))
    if workout.calories is not None:
        sub(lap, "Calories", f"{workout.calories:.0f}")
    sub(lap, "Intensity", "Active")
    sub(lap, "TriggerMethod", "Manual")
    track = sub(lap, "Track")
    for point in workout.stream:
        trackpoint = sub(track, "Trackpoint")
        sub(trackpoint, "Time", _iso_utc(point.time))
        if point.latitude is not None and point.longitude is not None:
            position = sub(trackpoint, "Position")
            sub(position, "LatitudeDegrees", f"{point.latitude:.7f}")
            sub(position, "LongitudeDegrees", f"{point.longitude:.7f}")
        if point.altitude is not None:
            sub(trackpoint, "AltitudeMeters", f"{point.altitude:.3f}".rstrip("0").rstrip("."))
        if point.distance is not None:
            sub(trackpoint, "DistanceMeters", f"{point.distance:.3f}".rstrip("0").rstrip("."))
        if point.heart_rate is not None:
            heart_rate = sub(trackpoint, "HeartRateBpm")
            sub(heart_rate, "Value", f"{point.heart_rate:.0f}")
        if point.cadence is not None:
            sub(trackpoint, "Cadence", f"{point.cadence:.0f}")
        if point.speed is not None or point.power is not None:
            extensions = sub(trackpoint, "Extensions")
            tpx = ET.SubElement(extensions, f"{{{AX_NS}}}TPX")
            if point.speed is not None:
                ET.SubElement(tpx, f"{{{AX_NS}}}Speed").text = (
                    f"{point.speed:.3f}".rstrip("0").rstrip(".")
                )
            if point.power is not None:
                ET.SubElement(tpx, f"{{{AX_NS}}}Watts").text = f"{point.power:.0f}"
    sub(activity, "Notes", f"XOSS workout {workout.workout_id}; sport={workout.sport_name}")
    creator = sub(activity, "Creator")
    sub(creator, "Name", "iGPSPORT同步助手")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def windows_overlap(
    first_start: datetime,
    first_duration: float | None,
    second_start: datetime,
    second_duration: float | None,
    *,
    tolerance_seconds: float = 300,
) -> bool:
    """Same-day time-window overlap, matching the official XOSS dedup rule."""

    first_start = first_start.astimezone(timezone.utc)
    second_start = second_start.astimezone(timezone.utc)
    if first_start.date() != second_start.date():
        return False
    first_end = first_start.timestamp() + max(0.0, first_duration or 0.0)
    second_end = second_start.timestamp() + max(0.0, second_duration or 0.0)
    return (
        first_start.timestamp() <= second_end + tolerance_seconds
        and second_start.timestamp() <= first_end + tolerance_seconds
    )


def merge_workouts(base: XossWorkout, detail: XossWorkout) -> XossWorkout:
    """Prefer detail fields when the official detail response actually has them."""

    detail_raw = detail.raw or {}
    has_title = any(
        key in detail_raw for key in ("title", "name", "workout_name", "workoutName")
    )
    title = detail.title if has_title and detail.title else base.title
    sport_code = detail.sport_code if detail.sport_code is not None else base.sport_code
    sport_name = (
        detail.sport_name if detail.sport_code is not None else base.sport_name
    )
    return XossWorkout(
        workout_id=base.workout_id,
        source_id=base.source_id,
        title=title,
        sport_code=sport_code,
        sport_name=sport_name,
        start_time=detail.start_time or base.start_time,
        end_time=detail.end_time or base.end_time,
        duration_seconds=(
            detail.duration_seconds
            if detail.duration_seconds is not None
            else base.duration_seconds
        ),
        distance_meters=(
            detail.distance_meters
            if detail.distance_meters is not None
            else base.distance_meters
        ),
        calories=(
            detail.calories if detail.calories is not None else base.calories
        ),
        raw_file_url=detail.raw_file_url or base.raw_file_url,
        raw=detail.raw or base.raw,
        stream=base.stream,
    )


def find_file_url(payload: Any) -> str | None:
    """Find an HTTP(S) raw activity file URL in an official MCP payload."""

    def visit(value: Any, depth: int) -> str | None:
        if depth > 6:
            return None
        if isinstance(value, dict):
            for key in (
                "fit_url",
                "fitUrl",
                "file_url",
                "fileUrl",
                "download_url",
                "downloadUrl",
                "raw_url",
                "rawUrl",
                "activity_file",
                "activityFile",
            ):
                candidate = value.get(key)
                if isinstance(candidate, str) and candidate.strip().startswith(
                    ("https://", "http://")
                ):
                    return candidate.strip()
                found = visit(candidate, depth + 1)
                if found:
                    return found
            # Only accept generic url/href when it clearly points at a file,
            # so a thumbnail/avatar URL can never be mistaken for a FIT file.
            for key in ("url", "href"):
                candidate = value.get(key)
                if isinstance(candidate, str) and _looks_like_activity_file(
                    candidate
                ):
                    return candidate.strip()
            for nested in value.values():
                found = visit(nested, depth + 1)
                if found:
                    return found
        elif isinstance(value, list):
            for item in value:
                found = visit(item, depth + 1)
                if found:
                    return found
        return None

    return visit(payload, 0)

def _looks_like_activity_file(url: str) -> bool:
    try:
        path = urlparse(url).path.lower()
    except ValueError:
        return False
    return path.endswith((".fit", ".tcx", ".gpx"))


def workout_time_window(
    workout: XossWorkout,
) -> tuple[datetime | None, datetime | None, float | None]:
    """Public helper returning the effective start/end/duration."""

    return _effective_times(workout)
