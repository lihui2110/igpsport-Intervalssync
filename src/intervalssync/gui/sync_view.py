"""主同步页面：连接状态、固定高度日志、统计、主操作和线程安全同步。"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import flet as ft

from ..igpsport.core import sync as igpsport_sync
from ..igpsport.workout import upload_workouts as igp_upload_workouts
from ..xoss.mcp import XossMcpClient
from ..xoss.sync import XossSyncConfig, sync_xoss_activities
from . import config as config_module
from . import localization
from . import secrets as secrets_module
from . import sync_log
from . import sync_tasks
from . import theme
from . import xoss_auth

# A page can be rebuilt while a job is still running. Keep a process-wide
# guard so a second sync cannot start in that window either.
_SYNC_LOCK = threading.Lock()
_LOG_HEIGHT = 190


@dataclass
class SyncViewHandle:
    """The scrollable sync content, fixed action area and live state."""

    control: ft.Control
    actions: ft.Control
    refresh_connections: Callable[..., None]
    logs: sync_log.SyncLogStore

    @property
    def ui(self) -> ft.Control:
        """A combined tree for tests/inspection; the app keeps the regions apart."""

        return ft.Column([self.control, self.actions])


def _stage_title(stage: str) -> str:
    return {
        sync_tasks.STAGE_ACTIVITY: "同步骑行活动",
        sync_tasks.STAGE_XOSS: "同步行者活动",
        sync_tasks.STAGE_WORKOUT: "推送训练课程",
        sync_tasks.STAGE_DONE: "同步完成",
    }.get(stage, "正在同步")


def _log_message_color(message: str) -> str:
    if message.startswith("✗") or "失败" in message[:8]:
        return ft.Colors.ERROR
    if message.startswith("⚠"):
        return theme.BRAND_ORANGE
    if message.startswith("✓") or message.startswith("同步完成"):
        return ft.Colors.TERTIARY
    if (
        message.startswith("阶段 ")
        or message.startswith("↻")
        or message in {"同步骑行活动", "同步行者活动", "推送训练课程"}
    ):
        return theme.BRAND_ORANGE
    return ft.Colors.ON_SURFACE


def build_sync_view(
    page: ft.Page,
    config: config_module.AppConfig,
    store: secrets_module.SecretStore,
    *,
    igpsport_connected: bool = False,
    intervals_connected: bool = False,
    xoss_connected: bool = False,
    on_open_settings: Callable[[ft.ControlEvent], object] | None = None,
) -> SyncViewHandle:
    is_mobile = theme.is_mobile(page)
    horizontal_padding = (
        theme.SPACE_MD if is_mobile else theme.SPACE_LG
    )
    # ------------------------------------------------------------------ #
    # Compact connection status chips — no large icons or tall card
    # ------------------------------------------------------------------ #
    def _status_chip(
        name: str,
        connected: bool,
    ) -> tuple[ft.Container, ft.Icon, ft.Text]:
        status_color = (
            ft.Colors.TERTIARY if connected else ft.Colors.ON_SURFACE_VARIANT
        )
        dot = ft.Icon(
            ft.Icons.CIRCLE,
            size=7,
            color=status_color,
        )
        status = ft.Text(
            "已连接" if connected else "未连接",
            size=10,
            weight=ft.FontWeight.W_600,
            color=status_color,
        )
        chip = ft.Container(
            key=f"status-{name}",
            expand=True,
            padding=ft.Padding(6, 6, 6, 6),
            border_radius=theme.RADIUS_SM,
            bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
            ink=True,
            on_click=on_open_settings,
            content=ft.Column(
                spacing=2,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Text(
                        name,
                        size=11,
                        weight=ft.FontWeight.W_600,
                        color=ft.Colors.ON_SURFACE,
                        no_wrap=True,
                        text_align=ft.TextAlign.CENTER,
                    ),
                    ft.Row(
                        spacing=4,
                        alignment=ft.MainAxisAlignment.CENTER,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[dot, status],
                    ),
                ],
            ),
        )
        return chip, dot, status

    igp_chip, igp_dot, igp_status = _status_chip(
        "iGPSPORT", igpsport_connected
    )
    intervals_chip, intervals_dot, intervals_status = _status_chip(
        "Intervals.icu", intervals_connected
    )
    xoss_chip, xoss_dot, xoss_status = _status_chip(
        "行者", xoss_connected
    )
    connection_card = ft.Row(
        key="sync-connections",
        spacing=8,
        controls=[igp_chip, intervals_chip, xoss_chip],
    )

    def _set_one_connection(dot: ft.Icon, text: ft.Text, connected: bool) -> None:
        color = (
            ft.Colors.TERTIARY if connected else ft.Colors.ON_SURFACE_VARIANT
        )
        dot.color = color
        text.value = "已连接" if connected else "未连接"
        text.color = color

    def refresh_connections(
        igpsport: bool,
        intervals: bool,
        xoss: bool = False,
    ) -> None:
        _set_one_connection(igp_dot, igp_status, igpsport)
        _set_one_connection(intervals_dot, intervals_status, intervals)
        _set_one_connection(xoss_dot, xoss_status, xoss)

    # ------------------------------------------------------------------ #
    # Log panel — fixed height, chronological, auto-scroll to newest bottom
    # ------------------------------------------------------------------ #
    log_history = sync_log.SyncLogStore()
    log = ft.ListView(
        key="sync-log-list",
        spacing=8,
        height=_LOG_HEIGHT,
        expand=False,
        # Newest entries are inserted at index 0 in a reversed list, so the
        # latest log is always pinned at the bottom even when the surrounding
        # page fits entirely on a large phone/tablet screen.
        reverse=True,
        auto_scroll=False,
        padding=ft.Padding(0, 0, 0, 0),
    )
    log_has_entries = False
    log_expanded = True

    log_count_text = ft.Text(
        "0 条",
        size=11,
        color=ft.Colors.ON_SURFACE_VARIANT,
    )
    log_toggle_icon = ft.Icon(
        ft.Icons.EXPAND_LESS_ROUNDED,
        size=18,
        color=ft.Colors.ON_SURFACE_VARIANT,
    )
    log_toggle_text = ft.Text(
        "收起",
        size=12,
        color=ft.Colors.ON_SURFACE_VARIANT,
    )

    def _append_empty_log() -> None:
        nonlocal log_has_entries
        log_history.clear()
        log.controls.clear()
        log.controls.append(
            ft.Text(
                "暂无同步日志。",
                size=12,
                color=ft.Colors.ON_SURFACE_VARIANT,
            )
        )
        log_has_entries = False
        log_count_text.value = "0 条"

    _append_empty_log()

    def append_log(message: str) -> None:
        nonlocal log_has_entries
        message = localization.localize_sync_message(message)
        kind_color = _log_message_color(message)
        record = log_history.append(message)
        if not log_has_entries:
            log.controls.clear()
            log_has_entries = True
        log.controls.insert(
            0,
            ft.Row(
                spacing=10,
                vertical_alignment=ft.CrossAxisAlignment.START,
                controls=[
                    ft.Text(
                        record.timestamp,
                        size=11,
                        color=ft.Colors.ON_SURFACE_VARIANT,
                        width=55,
                    ),
                    ft.Text(
                        message,
                        size=12,
                        selectable=True,
                        color=kind_color,
                        expand=True,
                        no_wrap=False,
                    ),
                ],
            ),
        )
        if len(log.controls) > log_history.visible_limit:
            del log.controls[log_history.visible_limit :]
        log_count_text.value = f"{len(log_history)} 条"
        page.update()

    log_body = ft.Container(
        key="sync-log-body",
        visible=True,
        padding=ft.Padding(0, 0, 0, 0),
        content=log,
    )

    def on_toggle_log(_: ft.ControlEvent) -> None:
        nonlocal log_expanded
        log_expanded = not log_expanded
        log_body.visible = log_expanded
        log_toggle_icon.icon = (
            ft.Icons.EXPAND_LESS_ROUNDED
            if log_expanded
            else ft.Icons.EXPAND_MORE_ROUNDED
        )
        log_toggle_text.value = "收起" if log_expanded else "展开"
        page.update()

    clear_log_button = ft.IconButton(
        icon=ft.Icons.DELETE_SWEEP_OUTLINED,
        icon_size=18,
        tooltip="清空日志",
        style=ft.ButtonStyle(
            color=ft.Colors.ON_SURFACE_VARIANT,
            padding=ft.Padding(0, 0, 0, 0),
        ),
    )
    log_toggle_button = ft.TextButton(
        key="sync-log-toggle",
        content=ft.Row(
            spacing=2,
            controls=[log_toggle_icon, log_toggle_text],
        ),
        style=ft.ButtonStyle(
            color=ft.Colors.ON_SURFACE_VARIANT,
            padding=ft.Padding(0, 0, 0, 0),
        ),
        on_click=on_toggle_log,
    )
    log_header = ft.Row(
        spacing=6,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        controls=[
            ft.Icon(
                ft.Icons.RECEIPT_LONG_OUTLINED,
                size=18,
                color=theme.BRAND_ORANGE,
            ),
            ft.Text(
                "同步日志",
                size=15,
                weight=ft.FontWeight.W_600,
                color=ft.Colors.ON_SURFACE,
            ),
            log_count_text,
            ft.Container(expand=True),
            clear_log_button,
            log_toggle_button,
        ],
    )
    log_panel = ft.Container(
        key="sync-log",
        bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
        border_radius=theme.RADIUS_LG,
        padding=ft.Padding(theme.SPACE_MD, 11, theme.SPACE_MD, 12),
        content=ft.Column(
            spacing=10,
            controls=[log_header, log_body],
        ),
    )

    # ------------------------------------------------------------------ #
    # Compact result summary — hidden until a sync finishes
    # ------------------------------------------------------------------ #
    last_sync_text = ft.Text(
        "最近同步：尚未同步",
        size=10,
        color=ft.Colors.ON_SURFACE_VARIANT,
    )

    def _metric(
        label: str,
        color: str = ft.Colors.ON_SURFACE,
    ) -> tuple[ft.Row, ft.Text, ft.Text]:
        label_text = ft.Text(
            f"{label}：",
            size=10,
            color=ft.Colors.ON_SURFACE_VARIANT,
        )
        value_text = ft.Text(
            "0",
            key=f"metric-{label}",
            size=15,
            weight=ft.FontWeight.W_700,
            color=color,
        )
        return (
            ft.Row(
                spacing=2,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[label_text, value_text],
            ),
            label_text,
            value_text,
        )

    success_metric, success_label, success_count_text = _metric(
        "成功", color=ft.Colors.TERTIARY
    )
    failure_metric, failure_label, failure_count_text = _metric("失败")
    skipped_metric, skipped_label, skipped_count_text = _metric("跳过")
    metric_labels = (success_label, failure_label, skipped_label)

    error_hint = ft.Text(
        "",
        size=10,
        color=ft.Colors.ON_ERROR_CONTAINER,
        visible=False,
    )
    workout_hint = ft.Text(
        "训练课程已上传至 iGPSPORT 云端，请打开 iGPSPORT App 同步至码表。",
        size=10,
        color=ft.Colors.ON_SURFACE_VARIANT,
        visible=False,
    )
    result_icon = ft.Icon(
        ft.Icons.SYNC_ROUNDED,
        size=18,
        color=ft.Colors.ON_SURFACE_VARIANT,
    )
    result_title = ft.Text(
        "同步结果",
        size=14,
        weight=ft.FontWeight.W_700,
        color=ft.Colors.ON_SURFACE_VARIANT,
    )
    result_area = ft.Container(
        key="sync-result",
        visible=False,
        bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
        border_radius=theme.RADIUS_LG,
        padding=ft.Padding(theme.SPACE_MD, 11, theme.SPACE_MD, 11),
        content=ft.Column(
            spacing=4,
            controls=[
                ft.Row(
                    spacing=6,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        result_icon,
                        result_title,
                    ],
                ),
                ft.Row(
                    spacing=10,
                    controls=[
                        ft.Container(expand=True, content=success_metric),
                        ft.Container(expand=True, content=failure_metric),
                        ft.Container(expand=True, content=skipped_metric),
                    ],
                ),
                ft.Row(
                    spacing=5,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        ft.Icon(
                            ft.Icons.SCHEDULE_ROUNDED,
                            size=12,
                            color=ft.Colors.ON_SURFACE_VARIANT,
                        ),
                        last_sync_text,
                    ],
                ),
                error_hint,
                workout_hint,
            ],
        ),
    )

    def _render_result(
        *,
        success: int,
        failures: int,
        skipped: int,
        workouts: int = 0,
    ) -> None:
        failed = failures > 0
        if failed:
            background = ft.Colors.ERROR_CONTAINER
            header_color = ft.Colors.ON_ERROR_CONTAINER
            accent_color = ft.Colors.ERROR
            result_icon.icon = ft.Icons.ERROR_ROUNDED
            result_title.value = "同步结束，有失败"
            stage_text.value = "同步结束，有失败"
            stage_icon.color = accent_color
            stage_icon.icon = ft.Icons.ERROR_ROUNDED
        else:
            background = ft.Colors.TERTIARY_CONTAINER
            header_color = ft.Colors.ON_TERTIARY_CONTAINER
            accent_color = ft.Colors.TERTIARY
            result_icon.icon = ft.Icons.CHECK_CIRCLE_ROUNDED
            result_title.value = "同步完成"
            stage_text.value = "同步完成"
            stage_icon.color = accent_color
            stage_icon.icon = ft.Icons.CHECK_CIRCLE_ROUNDED

        result_area.bgcolor = background
        result_icon.color = accent_color
        result_title.color = header_color
        for label in metric_labels:
            label.color = header_color
        success_count_text.color = header_color if failed else accent_color
        failure_count_text.color = accent_color if failed else header_color
        skipped_count_text.color = header_color
        last_sync_text.color = header_color
        workout_hint.color = header_color
        error_hint.color = header_color
        stage_text.color = ft.Colors.ON_SURFACE

        last_sync_text.value = (
            "最近同步：" + datetime.now().strftime("%Y-%m-%d %H:%M")
        )
        success_count_text.value = str(success)
        failure_count_text.value = str(failures)
        skipped_count_text.value = str(skipped)
        error_hint.value = (
            f"失败：{failures}，详细错误见同步日志。"
        )
        error_hint.visible = failed
        workout_hint.visible = workouts > 0
        result_area.visible = True

    # ------------------------------------------------------------------ #
    # Fixed action area — always above the Dock, outside the scroll content
    # ------------------------------------------------------------------ #
    stage_icon = ft.Icon(
        ft.Icons.SYNC_ROUNDED,
        size=14,
        color=ft.Colors.ON_SURFACE_VARIANT,
    )
    stage_text = ft.Text(
        "就绪",
        key="sync-stage",
        size=11,
        weight=ft.FontWeight.W_500,
        color=ft.Colors.ON_SURFACE_VARIANT,
    )
    stage_row = ft.Row(
        height=18,
        spacing=6,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        controls=[stage_icon, stage_text],
    )

    def _action_button(
        label: str,
        *,
        primary: bool,
    ) -> ft.FilledButton | ft.OutlinedButton:
        if primary:
            content = ft.Row(
                spacing=8,
                alignment=ft.MainAxisAlignment.CENTER,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Icon(ft.Icons.SYNC_ROUNDED, size=21),
                    ft.Text(
                        label,
                        size=16,
                        weight=ft.FontWeight.W_600,
                    ),
                ],
            )
            style = ft.ButtonStyle(
                color={
                    ft.ControlState.DEFAULT: theme.ON_BRAND,
                    ft.ControlState.DISABLED: ft.Colors.with_opacity(
                        0.62, theme.ON_BRAND
                    ),
                },
                bgcolor={
                    ft.ControlState.DEFAULT: theme.BRAND_ORANGE,
                    ft.ControlState.HOVERED: theme.BRAND_ORANGE_HOVER,
                    ft.ControlState.PRESSED: theme.BRAND_ORANGE_PRESSED,
                    ft.ControlState.DISABLED: ft.Colors.with_opacity(
                        0.35, theme.BRAND_ORANGE
                    ),
                },
                elevation=0,
                shape=ft.RoundedRectangleBorder(radius=26),
                padding=ft.Padding(
                    theme.SPACE_LG, 12, theme.SPACE_LG, 12
                ),
            )
            button = ft.FilledButton(
                content=content,
                height=52,
                style=style,
            )
        else:
            content = ft.Row(
                spacing=0,
                alignment=ft.MainAxisAlignment.CENTER,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Text(
                        label,
                        size=13,
                        weight=ft.FontWeight.W_600,
                        no_wrap=True,
                    )
                ],
            )
            style = ft.ButtonStyle(
                color=ft.Colors.ON_SURFACE,
                bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
                side=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT),
                shape=ft.RoundedRectangleBorder(radius=16),
                padding=ft.Padding(4, 6, 4, 6),
            )
            button = ft.OutlinedButton(
                content=content,
                height=46,
                style=style,
            )
        button.expand = True
        return button

    one_click_button = _action_button("一键双向同步", primary=True)
    activity_button = _action_button(
        "仅同步骑行活动",
        primary=False,
    )
    workout_button = _action_button(
        "仅推送训练课程",
        primary=False,
    )
    action_buttons: list[ft.FilledButton | ft.OutlinedButton] = [
        one_click_button,
        activity_button,
        workout_button,
    ]

    action_area = ft.Container(
        key="sync-actions",
        bgcolor=ft.Colors.SURFACE,
        border=ft.Border(
            top=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT)
        ),
        padding=ft.Padding(horizontal_padding, 6, horizontal_padding, 8),
        content=ft.Column(
            spacing=5,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            controls=[
                stage_row,
                ft.Row(spacing=0, controls=[one_click_button]),
                ft.Row(
                    spacing=6,
                    controls=[activity_button, workout_button],
                ),
            ],
        ),
    )

    busy = False

    def _reserve_sync() -> bool:
        nonlocal busy
        if busy or not _SYNC_LOCK.acquire(blocking=False):
            return False
        busy = True
        return True

    def _release_sync() -> None:
        nonlocal busy
        if busy:
            busy = False
            _SYNC_LOCK.release()

    def _notify(message: str) -> None:
        show_dialog = getattr(page, "show_dialog", None)
        if callable(show_dialog):
            show_dialog(ft.SnackBar(ft.Text(message)))
            page.update()

    def set_buttons_enabled(enabled: bool) -> None:
        for button in action_buttons:
            button.disabled = not enabled
        clear_log_button.disabled = not enabled

    def _prepare_ui(stage_title: str) -> None:
        stage_text.value = stage_title
        stage_text.color = ft.Colors.ON_SURFACE
        stage_icon.color = theme.BRAND_ORANGE
        stage_icon.icon = ft.Icons.SYNC_ROUNDED
        result_area.visible = False
        error_hint.visible = False
        workout_hint.visible = False
        set_buttons_enabled(False)
        page.update()

    def _finish_ui() -> None:
        try:
            set_buttons_enabled(True)
            page.update()
        finally:
            _release_sync()

    async def _run_in_thread(job: Callable[..., Any]) -> Any:
        """Run blocking sync work and marshal its callbacks onto the UI loop."""
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[tuple[str, str] | None] = asyncio.Queue()

        def emit_progress(message: str) -> None:
            loop.call_soon_threadsafe(queue.put_nowait, ("progress", message))

        def emit_stage(stage: str) -> None:
            loop.call_soon_threadsafe(queue.put_nowait, ("stage", stage))

        async def pump() -> None:
            while True:
                item = await queue.get()
                if item is None:
                    return
                kind, payload = item
                if kind == "progress":
                    append_log(payload)
                    page.update()
                else:
                    stage_text.value = _stage_title(payload)
                    stage_text.color = ft.Colors.ON_SURFACE
                    stage_icon.color = theme.BRAND_ORANGE
                    if payload in (
                        sync_tasks.STAGE_ACTIVITY,
                        sync_tasks.STAGE_XOSS,
                        sync_tasks.STAGE_WORKOUT,
                    ):
                        append_log(_stage_title(payload))
                    page.update()

        pump_task = asyncio.create_task(pump())
        try:
            return await asyncio.to_thread(job, emit_progress, emit_stage)
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, None)
            await pump_task

    async def _read_credentials() -> tuple[str, str] | None:
        if not config.igp_user:
            _notify("请先在设置中填写 iGPSPORT 账号和登录密码。")
            return None
        igp_password = await store.get(secrets_module.IGP_PASSWORD)
        if not igp_password:
            _notify("请先在设置中填写 iGPSPORT 账号和登录密码。")
            return None
        api_key = await store.get(secrets_module.INTERVALS_API_KEY)
        if not api_key:
            _notify("请先在设置中填写 Intervals.icu API Key。")
            return None
        return igp_password, api_key

    async def _read_one_click_inputs() -> tuple[str | None, str, Any] | None:
        api_key = await store.get(secrets_module.INTERVALS_API_KEY)
        if not api_key:
            _notify("请先在设置中填写 Intervals.icu API Key。")
            return None
        igp_password = None
        if config.igp_user:
            igp_password = await store.get(secrets_module.IGP_PASSWORD)
        try:
            xoss_session = await xoss_auth.load_xoss_session(store)
        except Exception as exc:  # noqa: BLE001 — show a recoverable error
            _notify(f"读取行者授权失败：{exc}")
            return None
        if igp_password is None and xoss_session is None:
            _notify("请先在设置中配置 iGPSPORT，或连接行者账号。")
            return None
        return igp_password, api_key, xoss_session

    def _log_stage_error(stage: str, error: str) -> None:
        append_log(
            f"✗ {stage}失败：" + localization.localize_error_message(error)
        )

    async def _run_one_click(_: ft.ControlEvent) -> None:
        if not _reserve_sync():
            _notify("已有同步任务正在进行，请等待完成。")
            return
        try:
            inputs = await _read_one_click_inputs()
            if inputs is None:
                return
            igp_password, api_key, xoss_session = inputs
            run_xoss = None
            if xoss_session is not None:
                loop = asyncio.get_running_loop()
                xoss_session.on_tokens_changed = (
                    xoss_auth.thread_safe_persister(store, loop)
                )

                def run_xoss(report, _stage):
                    client = XossMcpClient(xoss_session)
                    xoss_config = XossSyncConfig(
                        api_key=api_key,
                        download_dir=Path(config.download_dir),
                        max_activities=config.max_activities,
                        sync_days=config.xoss_sync_days,
                        force_resync=config.force_resync,
                        delete_after_upload=config.delete_after_upload,
                        uploaded_activities=config.xoss_uploaded_activities,
                        activity_windows=config.xoss_activity_windows,
                    )

                    def persist(mapping, windows):
                        config.xoss_uploaded_activities.update(mapping)
                        config.xoss_activity_windows.update(windows)
                        config_module.save(config)

                    return sync_xoss_activities(
                        xoss_config,
                        client,
                        progress=report,
                        on_activity_map=persist,
                    )

            _prepare_ui("正在准备同步…")
            try:
                result = await _run_in_thread(
                    lambda report, stage: sync_tasks.run_bidirectional_sync(
                        config,
                        igp_password=igp_password,
                        intervals_api_key=api_key,
                        progress=report,
                        on_stage=stage,
                        activity_sync_function=igpsport_sync,
                        workout_upload_function=igp_upload_workouts,
                        xoss_runner=run_xoss,
                    )
                )
            except Exception as exc:  # noqa: BLE001 — keep the UI recoverable
                append_log(
                    "✗ 同步异常："
                    + localization.localize_error_message(str(exc))
                )
                _notify("同步发生异常，请查看同步日志。")
                _render_result(success=0, failures=1, skipped=0)
                return

            if igp_password is None:
                append_log("iGPSPORT 未配置，跳过骑行活动同步。")
            elif result.activity_error:
                pass
            else:
                append_log(
                    "活动同步："
                    f"上传成功 {result.activity_uploaded}，"
                    f"已存在或跳过 {result.activity_skipped}，"
                    f"失败 {result.activity_failed}。"
                )

            if xoss_session is None:
                append_log("行者未连接，跳过行者活动同步。")

            if igp_password is None:
                append_log("iGPSPORT 未配置，跳过训练课程推送。")
            elif result.activity_error:
                append_log("已停止后续阶段，未推送训练课程。")
            elif result.workout_error:
                pass
            elif result.workouts is not None:
                append_log(
                    "训练课程推送："
                    f"推送成功 {result.workout_uploaded}，"
                    f"跳过 {result.workout_skipped}，"
                    f"失败 {result.workout_failed}。"
                )

            if result.activity_error or result.workout_error:
                append_log("同步中断，未完成全部阶段。")
            elif result.xoss_error:
                append_log("同步结束，有失败。")
            else:
                append_log("同步完成")

            if result.activities is not None:
                _set_one_connection(igp_dot, igp_status, True)
                _set_one_connection(intervals_dot, intervals_status, True)
            if result.workouts is not None:
                _set_one_connection(igp_dot, igp_status, True)
                _set_one_connection(intervals_dot, intervals_status, True)
            if result.xoss is not None:
                _set_one_connection(xoss_dot, xoss_status, True)
                _set_one_connection(intervals_dot, intervals_status, True)

            _render_result(
                success=result.success_count,
                failures=result.failure_count,
                skipped=result.skipped_count,
                workouts=result.workout_uploaded,
            )
            if result.activity_error:
                _notify("同步中断：活动同步失败，请查看同步日志。")
            elif result.workout_error:
                _notify("同步中断：训练课程推送失败，请查看同步日志。")
            elif result.xoss_error:
                _notify("行者活动同步失败，请查看同步日志。")
        finally:
            _finish_ui()

    async def _run_activity_only(_: ft.ControlEvent) -> None:
        if not _reserve_sync():
            _notify("已有同步任务正在进行，请等待完成。")
            return
        try:
            credentials = await _read_credentials()
            if credentials is None:
                return
            igp_password, api_key = credentials

            _prepare_ui("正在同步骑行活动…")
            try:
                result = await _run_in_thread(
                    lambda report, _stage: sync_tasks.run_igpsport_activity_sync(
                        config,
                        igp_password=igp_password,
                        intervals_api_key=api_key,
                        progress=report,
                        sync_function=igpsport_sync,
                    )
                )
            except Exception as exc:  # noqa: BLE001
                append_log(
                    "✗ 活动同步异常："
                    + localization.localize_error_message(str(exc))
                )
                _notify("活动同步失败，请查看同步日志。")
                _render_result(success=0, failures=1, skipped=0)
                return

            append_log(
                "活动同步："
                f"上传成功 {result.uploaded}，"
                f"已存在或跳过 {result.skipped + result.linked}，"
                f"失败 {result.failed}。"
            )
            append_log(
                "活动同步完成" if result.failed == 0 else "活动同步结束，部分项目失败"
            )
            _set_one_connection(igp_dot, igp_status, True)
            _set_one_connection(intervals_dot, intervals_status, True)
            _render_result(
                success=result.uploaded,
                failures=result.failed,
                skipped=result.skipped + result.linked,
            )
        finally:
            _finish_ui()

    async def _run_workout_only(_: ft.ControlEvent) -> None:
        if not _reserve_sync():
            _notify("已有同步任务正在进行，请等待完成。")
            return
        try:
            credentials = await _read_credentials()
            if credentials is None:
                return
            igp_password, api_key = credentials

            _prepare_ui("正在推送训练课程…")
            try:
                result = await _run_in_thread(
                    lambda report, _stage: sync_tasks.run_igpsport_workout_upload(
                        config,
                        igp_password=igp_password,
                        intervals_api_key=api_key,
                        progress=report,
                        upload_function=igp_upload_workouts,
                    )
                )
            except Exception as exc:  # noqa: BLE001
                append_log(
                    "✗ 训练课程推送异常："
                    + localization.localize_error_message(str(exc))
                )
                _notify("训练课程推送失败，请查看同步日志。")
                _render_result(success=0, failures=1, skipped=0)
                return

            append_log(
                "训练课程推送："
                f"推送成功 {result.uploaded}，"
                f"跳过 {result.skipped + result.no_steps}，"
                f"失败 {result.failed}。"
            )
            if result.uploaded:
                append_log(
                    "训练课程已上传至 iGPSPORT 云端，"
                    "请打开 iGPSPORT 手机 App 同步至码表。"
                )
            append_log(
                "训练课程推送完成"
                if result.failed == 0
                else "训练课程推送结束，部分项目失败"
            )
            _set_one_connection(igp_dot, igp_status, True)
            _set_one_connection(intervals_dot, intervals_status, True)
            _render_result(
                success=result.uploaded,
                failures=result.failed,
                skipped=result.skipped + result.no_steps,
                workouts=result.uploaded,
            )
        finally:
            _finish_ui()

    def on_clear_log(_: ft.ControlEvent) -> None:
        if busy:
            return
        _append_empty_log()
        page.update()

    one_click_button.on_click = _run_one_click  # type: ignore[union-attr]
    activity_button.on_click = _run_activity_only  # type: ignore[union-attr]
    workout_button.on_click = _run_workout_only  # type: ignore[union-attr]
    clear_log_button.on_click = on_clear_log

    control = ft.Column(
        spacing=10,
        controls=[
            connection_card,
            log_panel,
            result_area,
        ],
    )
    return SyncViewHandle(
        control=control,
        actions=action_area,
        refresh_connections=refresh_connections,
        logs=log_history,
    )
