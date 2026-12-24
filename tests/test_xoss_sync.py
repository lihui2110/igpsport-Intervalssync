from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from intervalssync.intervals_icu import ActivitySummary, ActivityUploadResult
from intervalssync.xoss.activity import normalize_stream, normalize_workout
from intervalssync.xoss.mcp import XossMcpError
from intervalssync.xoss import sync as xoss_sync
from intervalssync.xoss.sync import (
    XossSyncConfig,
    XossSyncError,
    sync_xoss_activities,
)


def _ms(value: datetime) -> int:
    return int(value.timestamp() * 1000)


NOW = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
START = NOW - timedelta(hours=4)


def _list_item(
    workout_id: int = 1,
    *,
    start: datetime = START,
    duration: int = 3600,
    distance: int = 25000,
    title: str = "晨骑",
) -> dict:
    return {
        "id": workout_id,
        "start_time": _ms(start),
        "duration": duration,
        "distance": distance,
        "sport": 3,
        "title": title,
    }


def _stream_payload(start: datetime = START) -> dict:
    return {
        "points": [
            {
                "time": _ms(start),
                "lat": 30.1,
                "lng": 120.1,
                "alt": 10.0,
                "distance": 0,
                "heart_rate": 140,
                "cadence": 85,
            },
            {
                "time": _ms(start + timedelta(minutes=1)),
                "lat": 30.2,
                "lng": 120.2,
                "alt": 11.0,
                "distance": 500,
                "heart_rate": 141,
                "cadence": 86,
            },
        ]
    }


class FakeClient:
    def __init__(self, list_payload, *, details=None, streams=None, fail_stream=()):
        self.list_payload = list_payload
        self.details = details or {}
        self.streams = streams or {}
        self.fail_stream = set(fail_stream)
        self.list_calls = []

    def list_workouts(self, **kwargs):
        self.list_calls.append(kwargs)
        return {"structuredContent": self.list_payload}

    def get_workout(self, workout_id):
        return {
            "structuredContent": self.details.get(
                workout_id, self.list_payload.get("results", [{}])[0]
            )
        }

    def get_workout_stream(self, workout_id):
        if workout_id in self.fail_stream:
            raise XossMcpError("offline stream")
        return {
            "structuredContent": self.streams.get(
                workout_id, {"points": []}
            )
        }


def _run(
    tmp_path,
    monkeypatch,
    *,
    items,
    streams=None,
    details=None,
    summaries=None,
    uploaded_activities=None,
    force_resync=False,
    max_activities=5,
    fail_stream=(),
    on_activity_map=None,
    delete_after_upload=False,
    fail_list=False,
):
    client = FakeClient(
        {"results": items},
        details=details,
        streams=streams,
        fail_stream=fail_stream,
    )
    if fail_list:
        client.list_workouts = lambda **kwargs: (_ for _ in ()).throw(
            XossMcpError("platform down")
        )
    upload_calls = []

    def upload(path, title, external_id, api_key):
        content = path.read_bytes()
        upload_calls.append(
            {
                "path": path,
                "content": content,
                "title": title,
                "external_id": external_id,
                "api_key": api_key,
            }
        )
        return ActivityUploadResult(f"icu-{external_id}", created=True)

    config = XossSyncConfig(
        api_key="api-key",
        download_dir=tmp_path,
        max_activities=max_activities,
        force_resync=force_resync,
        delete_after_upload=delete_after_upload,
        uploaded_activities=uploaded_activities or {},
    )
    progress = []
    result = sync_xoss_activities(
        config,
        client,
        now=NOW,
        progress=progress.append,
        on_activity_map=on_activity_map,
        summaries_fetcher=lambda *args: summaries or [],
        upload_function=upload,
    )
    return result, upload_calls, progress, config, client


def test_sync_uploads_official_stream_and_records_identity(
    tmp_path, monkeypatch
):
    result, uploads, progress, config, client = _run(
        tmp_path,
        monkeypatch,
        items=[_list_item(1)],
        streams={1: _stream_payload()},
        details={1: _list_item(1, title="晨骑详情")},
    )

    assert result.uploaded == 1
    assert result.failed == 0
    assert result.skipped == 0
    assert result.listed == 1
    assert len(uploads) == 1
    upload = uploads[0]
    assert upload["external_id"] == "xoss_1"
    assert upload["title"] == "晨骑详情"
    assert upload["path"].suffix == ".tcx"
    assert b"TrainingCenterDatabase" in upload["content"]
    assert b"30.1000000" in upload["content"]
    assert upload["content"].count(b"ns3") == 0  # valid non-reserved prefix
    assert config.uploaded_activities == {"1": "icu-xoss_1"}
    assert result.activity_windows["1"][0] == pytest.approx(START.timestamp())
    assert client.list_calls[0]["limit"] == 10
    assert any("行者活动同步：上传成功 1" in message for message in progress)


def test_sync_dedups_time_window_and_keeps_longer_activity(
    tmp_path, monkeypatch
):
    first = _list_item(1, start=START, duration=1800, title="短")
    second = _list_item(
        2, start=START + timedelta(minutes=5), duration=3600, title="长"
    )
    result, uploads, _, _, _ = _run(
        tmp_path,
        monkeypatch,
        items=[first, second],
        streams={1: _stream_payload(), 2: _stream_payload()},
    )

    assert result.uploaded == 1
    assert result.skipped == 1
    assert len(uploads) == 1
    assert uploads[0]["external_id"] == "xoss_2"


def test_sync_skips_activity_matching_existing_intervals_window(
    tmp_path, monkeypatch
):
    existing = ActivitySummary(
        "icu-igp",
        "igpsport_7",
        START,
        3600,
    )
    item = _list_item(1, start=START + timedelta(minutes=2))
    result, uploads, _, _, _ = _run(
        tmp_path,
        monkeypatch,
        items=[item],
        streams={1: _stream_payload()},
        summaries=[existing],
    )

    assert result.uploaded == 0
    assert result.skipped == 1
    assert uploads == []
    assert any("iGPSPORT" in reason for reason in result.skipped_reasons)


def test_sync_skips_existing_external_id_and_local_map(
    tmp_path, monkeypatch
):
    existing = ActivitySummary("icu-xoss", "xoss_1", START, 3600)
    result, uploads, _, _, _ = _run(
        tmp_path,
        monkeypatch,
        items=[_list_item(1)],
        streams={1: _stream_payload()},
        summaries=[existing],
    )
    assert result.skipped == 1
    assert uploads == []

    local_summary = ActivitySummary("icu-local", None, NOW, 1)
    result2, uploads2, _, _, _ = _run(
        tmp_path,
        monkeypatch,
        items=[_list_item(1, start=NOW)],
        streams={1: _stream_payload(start=NOW)},
        summaries=[local_summary],
        uploaded_activities={"1": "icu-local"},
    )
    assert result2.skipped == 1
    assert uploads2 == []


def test_sync_skips_missing_stream_without_upload(tmp_path, monkeypatch):
    result, uploads, progress, config, _ = _run(
        tmp_path,
        monkeypatch,
        items=[_list_item(1)],
        streams={1: {"points": []}},
    )

    assert result.uploaded == 0
    assert result.skipped == 1
    assert uploads == []
    assert config.uploaded_activities == {}
    assert any("未返回可用的轨迹点" in message for message in progress)


def test_sync_prefers_official_raw_file(tmp_path, monkeypatch):
    raw = bytearray(16)
    raw[8:12] = b".FIT"

    class RawResponse:
        headers = {"Content-Type": "application/octet-stream"}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def raise_for_status(self):
            return None

        def iter_content(self, chunk_size=1024):
            yield bytes(raw)

    monkeypatch.setattr(
        xoss_sync.requests, "get", lambda *args, **kwargs: RawResponse()
    )
    detail = _list_item(1)
    detail["file_url"] = "https://cdn.example.com/activity.fit"
    result, uploads, _, _, _ = _run(
        tmp_path,
        monkeypatch,
        items=[_list_item(1)],
        details={1: detail},
        streams={1: {"points": []}},
    )

    assert result.uploaded == 1
    assert uploads[0]["path"].suffix == ".fit"
    assert uploads[0]["content"][8:12] == b".FIT"


def test_sync_rejects_invalid_official_raw_file(tmp_path, monkeypatch):
    class RawResponse:
        headers = {"Content-Type": "application/octet-stream"}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def raise_for_status(self):
            return None

        def iter_content(self, chunk_size=1024):
            yield b"not a fit file"

    monkeypatch.setattr(
        xoss_sync.requests, "get", lambda *args, **kwargs: RawResponse()
    )
    detail = _list_item(1)
    detail["file_url"] = "https://cdn.example.com/activity.fit"
    result, uploads, _, _, _ = _run(
        tmp_path,
        monkeypatch,
        items=[_list_item(1)],
        details={1: detail},
        streams={1: {"points": []}},
    )

    assert result.uploaded == 0
    assert result.skipped == 1
    assert uploads == []


def test_sync_continues_after_one_activity_stream_failure(
    tmp_path, monkeypatch
):
    items = [
        _list_item(1, start=START, title="坏"),
        _list_item(2, start=START + timedelta(hours=2), title="好"),
    ]
    result, uploads, _, _, _ = _run(
        tmp_path,
        monkeypatch,
        items=items,
        streams={2: _stream_payload(START + timedelta(hours=2))},
        fail_stream={1},
    )

    assert result.uploaded == 1
    assert result.failed == 1
    assert result.skipped == 0
    assert uploads[0]["external_id"] == "xoss_2"


def test_sync_counts_invalid_list_records_as_failed(tmp_path, monkeypatch):
    items = [_list_item(1), {"no_id": True}]
    result, uploads, _, _, _ = _run(
        tmp_path,
        monkeypatch,
        items=items,
        streams={1: _stream_payload()},
    )

    assert result.listed == 2
    assert result.failed == 1
    assert result.uploaded == 1
    assert len(uploads) == 1


def test_sync_honors_max_activities(tmp_path, monkeypatch):
    items = [
        _list_item(1, start=START, title="一"),
        _list_item(2, start=START + timedelta(hours=1), title="二"),
        _list_item(3, start=START + timedelta(hours=2), title="三"),
    ]
    result, uploads, _, _, _ = _run(
        tmp_path,
        monkeypatch,
        items=items,
        streams={
            1: _stream_payload(START),
            2: _stream_payload(START + timedelta(hours=1)),
            3: _stream_payload(START + timedelta(hours=2)),
        },
        max_activities=1,
    )

    assert result.uploaded == 1
    assert len(uploads) == 1
    assert uploads[0]["external_id"] == "xoss_3"


def test_sync_platform_list_failure_raises(tmp_path, monkeypatch):
    with pytest.raises(XossMcpError):
        _run(
            tmp_path,
            monkeypatch,
            items=[],
            fail_list=True,
        )


def test_sync_persistence_failure_aborts_with_clear_error(
    tmp_path, monkeypatch
):
    def broken_persistence(*args):
        raise OSError("disk full")

    with pytest.raises(XossSyncError, match="保存行者同步记录失败"):
        _run(
            tmp_path,
            monkeypatch,
            items=[_list_item(1)],
            streams={1: _stream_payload()},
            on_activity_map=broken_persistence,
        )


def test_sync_force_resync_bypasses_existing_checks(tmp_path, monkeypatch):
    existing = ActivitySummary("icu-xoss", "xoss_1", START, 3600)
    result, uploads, _, _, _ = _run(
        tmp_path,
        monkeypatch,
        items=[_list_item(1)],
        streams={1: _stream_payload()},
        summaries=[existing],
        force_resync=True,
    )

    assert result.uploaded == 1
    assert len(uploads) == 1
