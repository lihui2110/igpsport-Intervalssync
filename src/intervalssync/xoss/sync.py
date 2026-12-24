"""Sync official XOSS activities to Intervals.icu.

The flow is:
  1. read recent workouts through the official MCP tool;
  2. remove duplicate uploads within XOSS and against Intervals.icu
     (original id / external_id plus same-day time-window overlap);
  3. prefer an official raw FIT/TCX/GPX URL, otherwise build TCX only from
     track points actually returned by the official stream tool;
  4. upload with the stable ``xoss_<workout id>`` external_id.

Missing track/sensor data is never invented. A workout without usable stream
data is skipped and reported instead of uploading a fabricated activity.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

import requests

from ..intervals_icu import (
    ActivitySummary,
    ActivityUploadResult,
    fetch_activity_summaries,
    upload_fit_file,
)
from .activity import (
    XossActivityError,
    XossWorkout,
    build_tcx,
    find_file_url,
    merge_workouts,
    normalize_stream,
    normalize_workout,
    normalize_workout_list,
    windows_overlap,
    workout_time_window,
)
from .mcp import XossMcpClient, XossMcpError, extract_payload

Progress = Callable[[str], None]
ActivityMapCallback = Callable[
    [dict[str, str], dict[str, list[float]]],
    None,
]


class XossSyncError(RuntimeError):
    """A platform-level XOSS sync error, including persistence failures."""


def _noop(_message: str) -> None:
    pass


@dataclass
class XossSyncConfig:
    api_key: str
    download_dir: Path
    max_activities: int = 5
    sync_days: int = 365
    tolerance_seconds: float = 300
    force_resync: bool = False
    delete_after_upload: bool = True
    uploaded_activities: dict[str, str] = field(default_factory=dict)
    activity_windows: dict[str, list[float]] = field(default_factory=dict)
    page_limit: int = 10
    max_pages: int = 20
    max_download_bytes: int = 20 * 1024 * 1024


@dataclass
class XossSyncResult:
    listed: int = 0
    uploaded: int = 0
    linked: int = 0
    skipped: int = 0
    failed: int = 0
    activities: list[XossWorkout] = field(default_factory=list)
    activity_map: dict[str, str] = field(default_factory=dict)
    activity_windows: dict[str, list[float]] = field(default_factory=dict)
    skipped_reasons: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def skipped_total(self) -> int:
        return self.skipped + self.linked


def _download_raw_file(
    url: str,
    dest_dir: Path,
    *,
    max_bytes: int,
) -> Path:
    if not url.lower().startswith("https://"):
        raise XossActivityError("行者返回的原始文件地址不是 HTTPS。")
    dest_dir.mkdir(parents=True, exist_ok=True)
    with requests.get(url, stream=True, timeout=90) as response:
        response.raise_for_status()
        content_type = (response.headers.get("Content-Type") or "").lower()
        extension = _file_extension(url, content_type)
        dest = dest_dir / f"xoss-{uuid.uuid4().hex}{extension}"
        total = 0
        try:
            with dest.open("wb") as handle:
                for chunk in response.iter_content(chunk_size=64 * 1024):
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > max_bytes:
                        raise XossActivityError(
                            "行者原始活动文件超过允许的大小。"
                        )
                    handle.write(chunk)
        except Exception:
            dest.unlink(missing_ok=True)
            raise
    if total == 0:
        dest.unlink(missing_ok=True)
        raise XossActivityError("行者原始活动文件为空。")
    if not _valid_activity_file(dest):
        dest.unlink(missing_ok=True)
        raise XossActivityError("行者原始活动文件不是有效的 FIT/TCX/GPX。")
    return dest


def _file_extension(url: str, content_type: str) -> str:
    path = urlparse(url).path.lower()
    for extension in (".fit", ".tcx", ".gpx"):
        if path.endswith(extension):
            return extension
    if "tcx" in content_type or "xml" in content_type:
        return ".tcx"
    if "gpx" in content_type:
        return ".gpx"
    return ".fit"


def _valid_activity_file(path: Path) -> bool:
    try:
        with path.open("rb") as handle:
            head = handle.read(8192)
    except OSError:
        return False
    extension = path.suffix.lower()
    if extension == ".fit":
        return len(head) >= 12 and head[8:12] == b".FIT"
    if extension == ".tcx":
        return b"TrainingCenterDatabase" in head
    if extension == ".gpx":
        return b"<gpx" in head.lower()
    return False


def _safe_name(workout_id: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", workout_id).strip("._")
    return (safe or "workout")[:80]


def _deduplicate_workouts(
    workouts: list[XossWorkout],
    *,
    tolerance_seconds: float,
) -> tuple[list[XossWorkout], int, list[str]]:
    """Remove exact-id and same-day time-window duplicate uploads."""

    reasons: list[str] = []
    by_id: dict[str, XossWorkout] = {}
    for workout in workouts:
        existing = by_id.get(workout.workout_id)
        if existing is None:
            by_id[workout.workout_id] = workout
            continue
        if (workout.duration_seconds or 0) > (existing.duration_seconds or 0):
            by_id[workout.workout_id] = workout
            reasons.append(
                f"行者活动 {existing.workout_id} 与 {workout.workout_id} 重复，保留时长更完整的记录。"
            )
        else:
            reasons.append(
                f"行者活动 {workout.workout_id} 与 {existing.workout_id} 重复，已跳过。"
            )
    unique = list(by_id.values())
    unique.sort(
        key=lambda item: (
            item.start_time is None,
            -(item.start_time.timestamp() if item.start_time else 0),
        )
    )
    kept: list[XossWorkout] = []
    for workout in unique:
        if workout.start_time is None:
            kept.append(workout)
            continue
        duplicate = None
        for candidate in kept:
            if candidate.start_time is None:
                continue
            if windows_overlap(
                candidate.start_time,
                candidate.duration_seconds,
                workout.start_time,
                workout.duration_seconds,
                tolerance_seconds=tolerance_seconds,
            ):
                duplicate = candidate
                break
        if duplicate is None:
            kept.append(workout)
        elif (workout.duration_seconds or 0) > (
            duplicate.duration_seconds or 0
        ):
            kept[kept.index(duplicate)] = workout
            reasons.append(
                f"行者活动 {duplicate.workout_id} 与 {workout.workout_id} 时间窗重叠，保留时长更完整的记录。"
            )
        else:
            reasons.append(
                f"行者活动 {workout.workout_id} 与 {duplicate.workout_id} 时间窗重叠，已跳过重复记录。"
            )
    kept.sort(
        key=lambda item: (
            item.start_time is None,
            -(item.start_time.timestamp() if item.start_time else 0),
        )
    )
    return kept, len(workouts) - len(kept), reasons


def _existing_duplicate_reason(
    workout: XossWorkout,
    *,
    summaries: list[ActivitySummary],
    existing_external_ids: set[str],
    tolerance_seconds: float,
) -> str | None:
    if workout.external_id in existing_external_ids:
        return "Intervals.icu 已存在相同 external_id"
    for summary in summaries:
        if summary.start_time is None or workout.start_time is None:
            continue
        if windows_overlap(
            summary.start_time,
            summary.duration_seconds,
            workout.start_time,
            workout.duration_seconds,
            tolerance_seconds=tolerance_seconds,
        ):
            return "与 Intervals.icu 现有活动时间窗重叠（可能来自 iGPSPORT）"
    return None


def _normalize_detail(payload: Any, base: XossWorkout) -> XossWorkout:
    if isinstance(payload, list):
        if not payload:
            return base
        payload = payload[0]
    try:
        detail = normalize_workout(payload)
    except (XossActivityError, ValueError, TypeError):
        return base
    return merge_workouts(base, detail)


def _last_reported(
    report: Progress,
    result: XossSyncResult,
    message: str,
) -> None:
    result.errors.append(message)
    report(message)


def sync_xoss_activities(
    config: XossSyncConfig,
    client: XossMcpClient,
    *,
    progress: Progress | None = None,
    now: datetime | None = None,
    on_activity_map: ActivityMapCallback | None = None,
    summaries_fetcher: Callable[..., list[ActivitySummary]] | None = None,
    upload_function: Callable[..., ActivityUploadResult | None] | None = None,
) -> XossSyncResult:
    """Fetch, deduplicate and upload recent XOSS activities.

    Platform-level failures (list or Intervals summary unavailable) raise and
    are isolated by the multi-platform orchestrator. Per-activity failures are
    counted and do not stop the remaining XOSS activities.
    """

    report = progress or _noop
    result = XossSyncResult()
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    max_activities = max(1, int(config.max_activities or 1))
    sync_days = max(1, int(config.sync_days or 1))
    start = now - timedelta(days=sync_days)
    start_ms = int(start.timestamp() * 1000)
    end_ms = int(now.timestamp() * 1000)
    summaries_fetcher = summaries_fetcher or fetch_activity_summaries
    upload_function = upload_function or upload_fit_file
    download_dir = Path(config.download_dir) / "xoss"

    report(f"行者：读取最近 {sync_days} 天的活动…")
    summaries = summaries_fetcher(
        config.api_key,
        (start - timedelta(days=1)).date(),
        (now + timedelta(days=1)).date(),
    )
    summary_ids = {summary.activity_id for summary in summaries}
    existing_external_ids = {
        summary.external_id
        for summary in summaries
        if summary.external_id
    }

    raw_workouts: list[XossWorkout] = []
    raw_errors: list[str] = []
    offset = 0
    pages = 0
    raw_target = max(max_activities * 3, 10)
    while (
        len(raw_workouts) + len(raw_errors) < raw_target
        and pages < max(1, int(config.max_pages or 1))
    ):
        page = client.list_workouts(
            start_timestamp=start_ms,
            end_timestamp=end_ms,
            limit=max(1, min(10, int(config.page_limit or 10))),
            offset=offset,
        )
        payload = extract_payload(page)
        batch, errors = normalize_workout_list(payload)
        raw_workouts.extend(batch)
        raw_errors.extend(errors)
        returned = len(batch) + len(errors)
        pages += 1
        if returned < max(1, min(10, int(config.page_limit or 10))):
            break
        offset += returned
    result.listed = len(raw_workouts) + len(raw_errors)
    result.failed += len(raw_errors)
    for message in raw_errors:
        report(f"行者：忽略无效活动：{message}")
    if len(raw_workouts) + len(raw_errors) == 0:
        report("行者：没有找到活动。")
        return result

    workouts, dedup_dropped, dedup_reasons = _deduplicate_workouts(
        raw_workouts,
        tolerance_seconds=config.tolerance_seconds,
    )
    result.skipped += dedup_dropped
    result.skipped_reasons.extend(dedup_reasons)
    for reason in dedup_reasons:
        report(f"行者：{reason}")
    if len(workouts) > max_activities:
        workouts = workouts[:max_activities]
    report(
        f"行者：去重后处理 {len(workouts)} 条（列表共 {result.listed} 条）。"
    )

    for workout in workouts:
        if not config.force_resync:
            reason = _existing_duplicate_reason(
                workout,
                summaries=summaries,
                existing_external_ids=existing_external_ids,
                tolerance_seconds=config.tolerance_seconds,
            )
            if reason is None and workout.workout_id in config.uploaded_activities:
                mapped_id = config.uploaded_activities[workout.workout_id]
                if mapped_id in summary_ids:
                    reason = "本地记录显示该活动已同步"
            if reason is not None:
                result.skipped += 1
                result.skipped_reasons.append(
                    f"行者活动 {workout.workout_id}：{reason}"
                )
                report(
                    f"行者：跳过 {workout.title}：{reason}。"
                )
                continue

        merged = workout
        try:
            detail_payload = extract_payload(
                client.get_workout(workout.source_id)
            )
            merged = _normalize_detail(detail_payload, workout)
        except (XossMcpError, requests.RequestException, ValueError) as exc:
            report(
                f"行者：读取 {workout.title} 详情失败，使用列表信息继续：{exc}"
            )

        raw_file_url = merged.raw_file_url
        report(f"行者：读取 {merged.title} 的轨迹…")
        try:
            stream_payload = extract_payload(
                client.get_workout_stream(merged.source_id)
            )
        except (XossMcpError, requests.RequestException, ValueError) as exc:
            result.failed += 1
            _last_reported(
                report,
                result,
                f"行者：{merged.title} 轨迹读取失败：{exc}",
            )
            continue
        if not raw_file_url:
            raw_file_url = find_file_url(stream_payload)
        try:
            points = normalize_stream(stream_payload, merged)
        except (ValueError, TypeError, KeyError) as exc:
            result.failed += 1
            _last_reported(
                report,
                result,
                f"行者：{merged.title} 轨迹解析失败：{exc}",
            )
            continue
        merged.stream = points
        result.activities.append(merged)

        temporary_path: Path | None = None
        try:
            if raw_file_url:
                report(f"行者：下载 {merged.title} 的官方原始文件…")
                temporary_path = _download_raw_file(
                    raw_file_url,
                    download_dir,
                    max_bytes=config.max_download_bytes,
                )
            else:
                if not points or not merged.has_meaningful_stream:
                    result.skipped += 1
                    reason = (
                        f"行者活动 {merged.workout_id}：官方接口未返回可用的轨迹点或传感器数据"
                    )
                    result.skipped_reasons.append(reason)
                    report(f"行者：跳过 {merged.title}：{reason}。")
                    continue
                report(f"行者：生成 {merged.title} 的 TCX…")
                data = build_tcx(merged)
                download_dir.mkdir(parents=True, exist_ok=True)
                temporary_path = (
                    download_dir / f"xoss-{_safe_name(merged.workout_id)}.tcx"
                )
                temporary_path.write_bytes(data)

            report(f"行者：上传 {merged.title} 到 Intervals.icu…")
            upload_result = upload_function(
                temporary_path,
                merged.title,
                merged.external_id,
                config.api_key,
            )
            if upload_result is None:
                result.failed += 1
                _last_reported(
                    report,
                    result,
                    f"行者：{merged.title} 上传失败（Intervals.icu 未接受文件）。",
                )
                continue
            result.activity_map[merged.workout_id] = upload_result.activity_id
            start_time, end_time, duration = workout_time_window(merged)
            if start_time is not None:
                if end_time is None:
                    end_time = start_time + timedelta(
                        seconds=max(0.0, duration or 0.0)
                    )
                window = [
                    start_time.timestamp(),
                    end_time.timestamp(),
                ]
                result.activity_windows[merged.workout_id] = window
                config.activity_windows[merged.workout_id] = window
            config.uploaded_activities[merged.workout_id] = (
                upload_result.activity_id
            )
            if upload_result.created:
                result.uploaded += 1
                report(f"行者：{merged.title} 已上传。")
            else:
                result.linked += 1
                report(f"行者：{merged.title} 已存在于 Intervals.icu，已关联。")
            if on_activity_map is not None:
                try:
                    on_activity_map(
                        {merged.workout_id: upload_result.activity_id},
                        (
                            {merged.workout_id: result.activity_windows[merged.workout_id]}
                            if merged.workout_id in result.activity_windows
                            else {}
                        ),
                    )
                except Exception as exc:  # noqa: BLE001 - persistence is fatal
                    raise XossSyncError(
                        f"保存行者同步记录失败：{exc}"
                    ) from exc
        except XossActivityError as exc:
            result.skipped += 1
            reason = f"行者活动 {merged.workout_id}：{exc}"
            result.skipped_reasons.append(reason)
            report(f"行者：跳过 {merged.title}：{reason}。")
        except (requests.RequestException, OSError, ValueError) as exc:
            result.failed += 1
            _last_reported(
                report,
                result,
                f"行者：{merged.title} 处理失败：{exc}",
            )
        finally:
            if (
                temporary_path is not None
                and config.delete_after_upload
                and temporary_path.exists()
            ):
                temporary_path.unlink(missing_ok=True)

    report(
        "行者活动同步："
        f"上传成功 {result.uploaded}，"
        f"已存在或跳过 {result.skipped_total}，"
        f"失败 {result.failed}。"
    )
    return result
