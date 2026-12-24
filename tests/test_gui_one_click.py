"""Offline tests for the new sync screen and one-click workflow."""

from __future__ import annotations

import asyncio
import threading

import flet as ft
import pytest

from intervalssync.gui import config as config_module
from intervalssync.gui import secrets as secrets_module
from intervalssync.gui import sync_tasks, sync_view
from intervalssync.igpsport import core
from intervalssync.igpsport.workout import WorkoutUploadResult
from intervalssync.xoss.sync import XossSyncResult


class FakePage:
    platform = ft.PagePlatform.WINDOWS
    theme_mode = ft.ThemeMode.LIGHT

    def __init__(self):
        self.updates = 0
        self.dialogs: list[ft.Control] = []

    def update(self) -> None:
        self.updates += 1

    def show_dialog(self, dialog: ft.Control) -> None:
        self.dialogs.append(dialog)


class FakeStore:
    def __init__(self, values: dict[str, str | None]):
        self._values = values

    async def get(self, key: str) -> str | None:
        return self._values.get(key)


def _walk(control, seen=None):
    if seen is None:
        seen = set()
    if id(control) in seen:
        return
    seen.add(id(control))
    yield control
    for attr in ("content", "title", "subtitle", "leading", "trailing"):
        child = getattr(control, attr, None)
        if isinstance(child, ft.Control):
            yield from _walk(child, seen)
    for child in getattr(control, "controls", None) or []:
        if isinstance(child, ft.Control):
            yield from _walk(child, seen)
    for option in getattr(control, "options", None) or []:
        yield from _walk(option, seen)


def _all_strings(control) -> list[str]:
    strings: list[str] = []
    for item in _walk(control):
        if isinstance(item, str):
            strings.append(item)
            continue
        for attr in ("value", "label", "helper_text", "helper", "tooltip", "text"):
            value = getattr(item, attr, None)
            if isinstance(value, str) and value:
                strings.append(value)
        content = getattr(item, "content", None)
        if isinstance(content, str):
            strings.append(content)
    return strings


def _button_label(button: ft.Control) -> str:
    content = getattr(button, "content", None)
    if isinstance(content, str):
        return content
    for child in _walk(button):
        if child is button:
            continue
        if isinstance(child, ft.Text) and child.value:
            return str(child.value)
    return ""


def _find_button(view: ft.Control, label: str):
    button_types = (ft.FilledButton, ft.OutlinedButton, ft.TextButton)
    return next(
        control
        for control in _walk(view)
        if isinstance(control, button_types) and _button_label(control) == label
    )


def _find_by_key(view: ft.Control, key: str):
    return next(
        control for control in _walk(view) if getattr(control, "key", None) == key
    )


def _metric_value(view: ft.Control, label: str) -> str:
    aliases = {
        "成功数量": "成功",
        "失败数量": "失败",
        "跳过数量": "跳过",
    }
    key = f"metric-{aliases.get(label, label)}"
    for control in _walk(view):
        if getattr(control, "key", None) == key:
            return str(control.value)
    raise AssertionError(f"metric not found: {label}")


def _log_texts(view: ft.Control) -> list[str]:
    log_list = _find_by_key(view, "sync-log-list")
    messages: list[str] = []
    for child in reversed(log_list.controls):
        if isinstance(child, ft.Text):
            messages.append(str(child.value))
        elif isinstance(child, ft.Row):
            texts = [
                item for item in child.controls if isinstance(item, ft.Text)
            ]
            if texts:
                messages.append(str(texts[-1].value))
    return messages


@pytest.fixture
def saved_config(tmp_path, monkeypatch):
    monkeypatch.setattr(config_module, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config_module, "CONFIG_PATH", tmp_path / "config.json")
    config = config_module.AppConfig(
        igp_user="tester",
        download_dir=str(tmp_path),
    )
    config_module.save(config)
    return config


def _store() -> FakeStore:
    return FakeStore(
        {
            "igp_password": "test-password",
            "intervals_api_key": "test-api-key",
        }
    )


def test_sync_view_has_compact_top_content_and_fixed_action_area(
    saved_config,
):
    page = FakePage()
    handle = sync_view.build_sync_view(
        page,
        saved_config,
        _store(),
        igpsport_connected=True,
        intervals_connected=True,
        xoss_connected=True,
    )
    view = handle.ui
    strings = _all_strings(view)

    for expected in (
        "iGPSPORT",
        "Intervals.icu",
        "行者",
        "已连接",
        "同步日志",
        "成功：",
        "失败：",
        "跳过：",
        "一键双向同步",
        "仅同步骑行活动",
        "仅推送训练课程",
    ):
        assert expected in strings

    for forbidden in (
        "Bryton",
        "Dropbox",
        "Ko-fi",
        "赞助",
        "打赏",
        "支持开发",
        "成就",
        "里程碑",
        "LIFETIME SYNCS",
        "关于",
    ):
        assert all(forbidden not in value for value in strings), forbidden

    connections = _find_by_key(view, "sync-connections")
    assert isinstance(connections, ft.Row)
    assert [chip.key for chip in connections.controls] == [
        "status-iGPSPORT",
        "status-Intervals.icu",
        "status-行者",
    ]
    for chip in connections.controls:
        assert isinstance(chip.content, ft.Column)
        assert len(chip.content.controls) == 2
        assert isinstance(chip.content.controls[0], ft.Text)
        assert isinstance(chip.content.controls[1], ft.Row)

    stage = _find_by_key(view, "sync-stage")
    assert stage.value == "就绪"
    assert _find_by_key(view, "sync-result").visible is False
    assert _find_by_key(view, "sync-log-body").visible is True
    log_list = _find_by_key(view, "sync-log-list")
    assert isinstance(log_list, ft.ListView)
    assert log_list.height == 190
    assert log_list.expand is False
    assert log_list.auto_scroll is False
    assert log_list.reverse is True
    assert _log_texts(view) == ["暂无同步日志。"]
    assert _find_button(view, "收起").disabled is False

    walked = list(_walk(handle.control))
    log_position = walked.index(_find_by_key(handle.control, "sync-log"))
    result_position = walked.index(
        _find_by_key(handle.control, "sync-result")
    )
    assert log_position < result_position
    assert not any(
        isinstance(control, (ft.FilledButton, ft.OutlinedButton))
        for control in walked
    )

    actions = handle.actions
    assert isinstance(actions, ft.Container)
    assert actions.key == "sync-actions"
    primary = _find_button(actions, "一键双向同步")
    assert isinstance(primary, ft.FilledButton)
    assert primary.style.bgcolor[ft.ControlState.DEFAULT] == "#FF4D00"
    assert primary.style.color[ft.ControlState.DEFAULT] == "#FFFFFF"
    assert primary.height == 52
    assert _find_button(actions, "仅同步骑行活动").disabled is False
    assert _find_button(actions, "仅推送训练课程").disabled is False
    for label in ("仅同步骑行活动", "仅推送训练课程"):
        secondary = _find_button(actions, label)
        assert isinstance(secondary, ft.OutlinedButton)
        assert isinstance(secondary.content, ft.Row)
        assert secondary.content.alignment == ft.MainAxisAlignment.CENTER
        assert secondary.height == 46
    assert _metric_value(view, "成功数量") == "0"
    assert _metric_value(view, "失败数量") == "0"
    assert _metric_value(view, "跳过数量") == "0"


def test_log_area_can_be_collapsed_and_expanded(saved_config):
    page = FakePage()
    view = sync_view.build_sync_view(page, saved_config, _store()).ui
    body = _find_by_key(view, "sync-log-body")

    toggle = _find_button(view, "收起")
    toggle.on_click(None)
    assert body.visible is False
    assert _button_label(toggle) == "展开"

    toggle = _find_button(view, "展开")
    toggle.on_click(None)
    assert body.visible is True
    assert _button_label(toggle) == "收起"


def test_one_click_shows_latest_first_result_stats_and_restores_ui(
    saved_config, monkeypatch
):
    page = FakePage()
    calls: list[str] = []

    def fake_activity(sync_config, *, progress=None, on_activity_map=None):
        calls.append("activity")
        if progress:
            progress("Found 2 activities.")
        return core.SyncResult(
            uploaded=2,
            linked=1,
            skipped=1,
            failed=0,
            activity_map={"1": "a", "2": "b"},
        )

    def fake_workout(upload_config, *, progress=None):
        calls.append("workout")
        if progress:
            progress("Found 2 planned workouts.")
        return WorkoutUploadResult(
            uploaded=3,
            skipped=1,
            no_steps=1,
            failed=0,
            uploaded_map={"event-1": 101},
        )

    monkeypatch.setattr(sync_view, "igpsport_sync", fake_activity)
    monkeypatch.setattr(sync_view, "igp_upload_workouts", fake_workout)

    view = sync_view.build_sync_view(page, saved_config, _store()).ui
    asyncio.run(_find_button(view, "一键双向同步").on_click(None))

    assert calls == ["activity", "workout"]
    logs = _log_texts(view)
    joined = "\n".join(logs)
    assert logs[-1] == "同步完成"
    assert logs.index("同步骑行活动") < logs.index("推送训练课程")
    assert "找到 2 条活动。" in logs
    assert "找到 2 个计划训练课程。" in logs
    assert "活动同步：上传成功 2，已存在或跳过 2，失败 0。" in joined
    assert "训练课程推送：推送成功 3，跳过 2，失败 0。" in joined

    assert _find_by_key(view, "sync-result").visible is True
    assert (
        _find_by_key(view, "sync-result").bgcolor
        == ft.Colors.TERTIARY_CONTAINER
    )
    assert _metric_value(view, "成功数量") == "5"
    assert _metric_value(view, "失败数量") == "0"
    assert _metric_value(view, "跳过数量") == "4"

    last_sync = next(
        text
        for text in _all_strings(view)
        if text.startswith("最近同步：")
    )
    assert "尚未同步" not in last_sync

    workout_hint = next(
        text
        for text in _walk(view)
        if isinstance(text, ft.Text)
        and str(text.value).startswith("训练课程已上传至 iGPSPORT 云端")
    )
    assert workout_hint.visible is True

    assert _find_by_key(view, "sync-stage").value == "同步完成"
    assert _find_by_key(view, "sync-result").visible is True
    assert _find_by_key(view, "sync-log-body").visible is True
    assert _find_button(view, "一键双向同步").disabled is False
    assert _find_button(view, "仅同步骑行活动").disabled is False
    assert _find_button(view, "仅推送训练课程").disabled is False

    assert config_module.load().uploaded_activities == {"1": "a", "2": "b"}
    assert config_module.load().uploaded_workouts == {"event-1": 101}
    assert page.dialogs == []


def test_first_stage_error_stops_workouts_and_restores_ui(
    saved_config, monkeypatch
):
    page = FakePage()
    workout_called: list[str] = []

    def failing_activity(*_args, **_kwargs):
        raise core.SyncError("iGPSPORT login failed: Password error")

    def workout(*_args, **_kwargs):
        workout_called.append("workout")
        return WorkoutUploadResult(uploaded=1)

    monkeypatch.setattr(sync_view, "igpsport_sync", failing_activity)
    monkeypatch.setattr(sync_view, "igp_upload_workouts", workout)

    view = sync_view.build_sync_view(page, saved_config, _store()).ui
    asyncio.run(_find_button(view, "一键双向同步").on_click(None))

    joined = "\n".join(_log_texts(view))
    assert workout_called == []
    assert "✗ 活动同步失败" in joined
    assert "已停止后续阶段，未推送训练课程。" in joined
    assert "同步中断，未完成全部阶段。" in joined
    assert _metric_value(view, "成功数量") == "0"
    assert _metric_value(view, "失败数量") == "1"
    assert _metric_value(view, "跳过数量") == "0"
    assert (
        _find_by_key(view, "sync-result").bgcolor
        == ft.Colors.ERROR_CONTAINER
    )
    assert _find_by_key(view, "sync-stage").value == "同步结束，有失败"
    assert _find_by_key(view, "sync-result").visible is True
    assert _find_button(view, "一键双向同步").disabled is False
    assert any(
        "同步中断：活动同步失败" in text
        for dialog in page.dialogs
        for text in _all_strings(dialog)
    )


def test_second_stage_error_preserves_activity_and_restores_ui(
    saved_config, monkeypatch
):
    page = FakePage()

    def activity(*_args, **_kwargs):
        return core.SyncResult(uploaded=1)

    def failing_workout(*_args, **_kwargs):
        raise ConnectionError("network down")

    monkeypatch.setattr(sync_view, "igpsport_sync", activity)
    monkeypatch.setattr(sync_view, "igp_upload_workouts", failing_workout)

    view = sync_view.build_sync_view(page, saved_config, _store()).ui
    asyncio.run(_find_button(view, "一键双向同步").on_click(None))

    joined = "\n".join(_log_texts(view))
    assert "活动同步：上传成功 1，已存在或跳过 0，失败 0。" in joined
    assert "✗ 训练课程推送失败" in joined
    assert "同步中断，未完成全部阶段。" in joined
    assert _metric_value(view, "成功数量") == "1"
    assert _metric_value(view, "失败数量") == "1"
    assert _metric_value(view, "跳过数量") == "0"
    assert (
        _find_by_key(view, "sync-result").bgcolor
        == ft.Colors.ERROR_CONTAINER
    )
    assert _find_by_key(view, "sync-stage").value == "同步结束，有失败"
    assert _find_by_key(view, "sync-result").visible is True
    assert _find_button(view, "一键双向同步").disabled is False
    assert any(
        "训练课程推送失败" in text
        for dialog in page.dialogs
        for text in _all_strings(dialog)
    )


def test_workout_only_shows_cloud_hint(saved_config, monkeypatch):
    page = FakePage()
    monkeypatch.setattr(
        sync_view,
        "igp_upload_workouts",
        lambda upload_config, *, progress=None: WorkoutUploadResult(
            uploaded=1,
            failed=0,
            uploaded_map={"event-1": 42},
        ),
    )

    view = sync_view.build_sync_view(page, saved_config, _store()).ui
    asyncio.run(_find_button(view, "仅推送训练课程").on_click(None))

    logs = "\n".join(_log_texts(view))
    assert "训练课程推送：推送成功 1，跳过 0，失败 0。" in logs
    assert "训练课程已上传至 iGPSPORT 云端" in logs
    assert _metric_value(view, "成功数量") == "1"
    assert _metric_value(view, "失败数量") == "0"
    assert _metric_value(view, "跳过数量") == "0"
    workout_hint = next(
        text
        for text in _walk(view)
        if isinstance(text, ft.Text)
        and str(text.value).startswith("训练课程已上传至 iGPSPORT 云端")
    )
    assert workout_hint.visible is True


def test_one_click_guard_prevents_duplicate_start_and_recovers_on_crash(
    saved_config, monkeypatch
):
    page = FakePage()
    started = threading.Event()
    release = threading.Event()

    def crashing_job(*_args, **_kwargs):
        started.set()
        if not release.wait(10):
            raise RuntimeError("test timeout")
        raise RuntimeError("network failed")

    monkeypatch.setattr(sync_tasks, "run_bidirectional_sync", crashing_job)

    view = sync_view.build_sync_view(page, saved_config, _store()).ui
    button = _find_button(view, "一键双向同步")
    stage = _find_by_key(view, "sync-stage")
    result_area = _find_by_key(view, "sync-result")

    def run_handler() -> None:
        asyncio.run(button.on_click(None))

    thread = threading.Thread(target=run_handler, daemon=True)
    thread.start()
    try:
        assert started.wait(5)
        assert button.disabled is True
        assert stage.value != "就绪"
        assert result_area.visible is False
        assert _find_button(view, "仅同步骑行活动").disabled is True
        assert _find_button(view, "仅推送训练课程").disabled is True

        # A second click while the first job is blocked must not start work.
        asyncio.run(button.on_click(None))
        assert any(
            "已有同步任务正在进行" in text
            for dialog in page.dialogs
            for text in _all_strings(dialog)
        )
    finally:
        release.set()
        thread.join(5)

    assert not thread.is_alive()
    assert button.disabled is False
    assert stage.value == "同步结束，有失败"
    assert result_area.visible is True
    assert _find_button(view, "仅同步骑行活动").disabled is False
    assert "✗ 同步异常：network failed" in "\n".join(_log_texts(view))
    assert _metric_value(view, "失败数量") == "1"
    assert (
        _find_by_key(view, "sync-result").bgcolor
        == ft.Colors.ERROR_CONTAINER
    )


def test_connection_refresh_hook_updates_all_platforms(saved_config):
    page = FakePage()
    handle = sync_view.build_sync_view(
        page,
        saved_config,
        _store(),
        igpsport_connected=False,
        intervals_connected=False,
    )
    view = handle.ui
    assert "未连接" in _all_strings(view)

    handle.refresh_connections(True, True, True)

    strings = _all_strings(view)
    assert strings.count("已连接") >= 2
    assert "未连接" not in strings


def test_log_100_plus_entries_keep_fixed_height_and_auto_scroll(
    saved_config, monkeypatch
):
    page = FakePage()

    def noisy_activity(*_args, **_kwargs):
        for index in range(120):
            if _kwargs.get("progress"):
                _kwargs["progress"](f"Progress {index}")
        return core.SyncResult(uploaded=1)

    monkeypatch.setattr(sync_view, "igpsport_sync", noisy_activity)
    handle = sync_view.build_sync_view(page, saved_config, _store())
    content = handle.control
    view = handle.ui
    log_list = _find_by_key(content, "sync-log-list")
    log_panel = _find_by_key(content, "sync-log")
    layout_before = [id(child) for child in content.controls]
    panel_children_before = [id(child) for child in log_panel.content.controls]
    height_before = log_list.height

    asyncio.run(
        _find_button(view, "仅同步骑行活动").on_click(None)
    )

    logs = _log_texts(view)
    assert len(logs) == 122
    assert logs[0] == "Progress 0"
    assert logs[-2] == "活动同步：上传成功 1，已存在或跳过 0，失败 0。"
    assert logs[-1] == "活动同步完成"
    assert log_list.height == height_before == 190
    assert log_list.expand is False
    assert log_list.auto_scroll is False
    assert log_list.reverse is True
    assert [id(child) for child in content.controls] == layout_before
    assert [id(child) for child in log_panel.content.controls] == (
        panel_children_before
    )
    assert len(handle.logs.records) == 122
    assert len(handle.logs.visible_records()) == 122


def test_log_ui_is_bounded_but_history_is_preserved(saved_config, monkeypatch):
    page = FakePage()

    def noisy_activity(*_args, **_kwargs):
        for index in range(250):
            if _kwargs.get("progress"):
                _kwargs["progress"](f"Progress {index}")
        return core.SyncResult(uploaded=1)

    monkeypatch.setattr(sync_view, "igpsport_sync", noisy_activity)
    handle = sync_view.build_sync_view(page, saved_config, _store())
    view = handle.ui

    asyncio.run(
        _find_button(view, "仅同步骑行活动").on_click(None)
    )

    logs = _log_texts(view)
    assert len(logs) == 200
    assert logs[0] == "Progress 52"
    assert logs[-1] == "活动同步完成"
    assert "Progress 0" not in logs
    log_list = _find_by_key(view, "sync-log-list")
    assert log_list.height == 190
    assert log_list.expand is False
    assert log_list.auto_scroll is False
    assert len(handle.logs.records) == 252
    assert len(handle.logs.visible_records()) == 200


def _xoss_store(*, include_xoss=True, include_igp=True):
    values = {
        secrets_module.INTERVALS_API_KEY: "test-api-key",
    }
    if include_igp:
        values[secrets_module.IGP_PASSWORD] = "test-password"
    if include_xoss:
        values[secrets_module.XOSS_CLIENT_ID] = "client-1"
        values[secrets_module.XOSS_ACCESS_TOKEN] = "access-1"
        values[secrets_module.XOSS_REFRESH_TOKEN] = "refresh-1"
    return FakeStore(values)


def test_one_click_xoss_only_uploads_and_skips_igpsport(
    saved_config, monkeypatch
):
    saved_config.igp_user = ""
    page = FakePage()
    xoss_calls = []

    def fake_xoss(xoss_config, client, *, progress=None, on_activity_map=None):
        xoss_calls.append(xoss_config)
        if progress:
            progress("行者：测试活动")
        return XossSyncResult(uploaded=2, skipped=1)

    def should_not_run(*args, **kwargs):
        raise AssertionError("iGPSPORT must be skipped for a XOSS-only setup")

    monkeypatch.setattr(sync_view, "sync_xoss_activities", fake_xoss)
    monkeypatch.setattr(sync_view, "igpsport_sync", should_not_run)

    view = sync_view.build_sync_view(
        page, saved_config, _xoss_store(include_igp=False)
    ).ui
    asyncio.run(_find_button(view, "一键双向同步").on_click(None))

    assert len(xoss_calls) == 1
    logs = "\n".join(_log_texts(view))
    assert "同步行者活动" in logs
    assert "行者：测试活动" in logs
    assert "iGPSPORT 未配置，跳过骑行活动同步。" in logs
    assert "iGPSPORT 未配置，跳过训练课程推送。" in logs
    assert _metric_value(view, "成功数量") == "2"
    assert _metric_value(view, "失败数量") == "0"
    assert _metric_value(view, "跳过数量") == "1"
    assert _find_by_key(view, "sync-result").visible is True
    assert _find_by_key(view, "sync-stage").value == "同步完成"
    assert "已连接" in _all_strings(_find_by_key(view, "status-行者"))
    assert page.dialogs == []


def test_one_click_xoss_error_does_not_stop_igpsport(
    saved_config, monkeypatch
):
    page = FakePage()
    calls = []

    def activity(sync_config, *, progress=None, on_activity_map=None):
        calls.append("activity")
        return core.SyncResult(uploaded=1)

    def workout(upload_config, *, progress=None):
        calls.append("workout")
        return WorkoutUploadResult(uploaded=1)

    def xoss_error(*args, **kwargs):
        calls.append("xoss")
        raise RuntimeError("xoss down")

    monkeypatch.setattr(sync_view, "igpsport_sync", activity)
    monkeypatch.setattr(sync_view, "igp_upload_workouts", workout)
    monkeypatch.setattr(sync_view, "sync_xoss_activities", xoss_error)

    view = sync_view.build_sync_view(
        page, saved_config, _xoss_store()
    ).ui
    asyncio.run(_find_button(view, "一键双向同步").on_click(None))

    assert calls == ["activity", "xoss", "workout"]
    logs = "\n".join(_log_texts(view))
    assert "✗ 行者活动同步失败" in logs
    assert "活动同步：上传成功 1" in logs
    assert "训练课程推送：推送成功 1" in logs
    assert "同步结束，有失败。" in logs
    assert _find_by_key(view, "sync-stage").value == "同步结束，有失败"
    assert _find_by_key(view, "sync-result").bgcolor == ft.Colors.ERROR_CONTAINER
    assert _metric_value(view, "成功数量") == "2"
    assert _metric_value(view, "失败数量") == "1"
    assert any(
        "行者活动同步失败" in text
        for dialog in page.dialogs
        for text in _all_strings(dialog)
    )


def test_one_click_igpsport_failure_still_runs_xoss(
    saved_config, monkeypatch
):
    page = FakePage()
    calls = []

    def activity(*args, **kwargs):
        calls.append("activity")
        raise RuntimeError("igp down")

    def workout(*args, **kwargs):
        calls.append("workout")
        return WorkoutUploadResult(uploaded=1)

    def xoss(*args, **kwargs):
        calls.append("xoss")
        return XossSyncResult(uploaded=1)

    monkeypatch.setattr(sync_view, "igpsport_sync", activity)
    monkeypatch.setattr(sync_view, "igp_upload_workouts", workout)
    monkeypatch.setattr(sync_view, "sync_xoss_activities", xoss)

    view = sync_view.build_sync_view(
        page, saved_config, _xoss_store()
    ).ui
    asyncio.run(_find_button(view, "一键双向同步").on_click(None))

    assert calls == ["activity", "xoss"]
    logs = "\n".join(_log_texts(view))
    assert "✗ 活动同步失败" in logs
    assert "已停止后续阶段，未推送训练课程。" in logs
    assert "同步中断，未完成全部阶段。" in logs
    assert _metric_value(view, "成功数量") == "1"
    assert _metric_value(view, "失败数量") == "1"
    assert _find_by_key(view, "sync-result").bgcolor == ft.Colors.ERROR_CONTAINER


def test_one_click_without_xoss_tokens_skips_xoss(
    saved_config, monkeypatch
):
    page = FakePage()
    calls = []

    def xoss(*args, **kwargs):
        calls.append("xoss")
        return XossSyncResult()

    monkeypatch.setattr(sync_view, "sync_xoss_activities", xoss)
    monkeypatch.setattr(sync_view, "igpsport_sync", lambda *a, **kw: core.SyncResult())
    monkeypatch.setattr(
        sync_view,
        "igp_upload_workouts",
        lambda *a, **kw: WorkoutUploadResult(),
    )

    view = sync_view.build_sync_view(
        page, saved_config, _xoss_store(include_xoss=False)
    ).ui
    asyncio.run(_find_button(view, "一键双向同步").on_click(None))

    assert calls == []
    logs = "\n".join(_log_texts(view))
    assert "行者未连接，跳过行者活动同步。" in logs


def test_one_click_without_any_source_does_not_sync(
    saved_config, monkeypatch
):
    saved_config.igp_user = ""
    page = FakePage()
    called = []
    monkeypatch.setattr(
        sync_view,
        "sync_xoss_activities",
        lambda *a, **kw: called.append("xoss") or XossSyncResult(),
    )
    monkeypatch.setattr(
        sync_view,
        "igpsport_sync",
        lambda *a, **kw: called.append("igp") or core.SyncResult(),
    )

    view = sync_view.build_sync_view(
        page,
        saved_config,
        FakeStore({secrets_module.INTERVALS_API_KEY: "test-api-key"}),
    ).ui
    asyncio.run(_find_button(view, "一键双向同步").on_click(None))

    assert called == []
    assert _find_by_key(view, "sync-result").visible is False
    assert any(
        "请先在设置中配置 iGPSPORT，或连接行者账号" in text
        for dialog in page.dialogs
        for text in _all_strings(dialog)
    )
