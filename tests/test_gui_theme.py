"""Theme contract tests for the new brand and system-following colors."""

from __future__ import annotations

import flet as ft

from intervalssync.gui import theme


class FakePage:
    theme_mode = ft.ThemeMode.SYSTEM
    platform_brightness = ft.Brightness.LIGHT
    platform = ft.PagePlatform.ANDROID

    def __init__(self):
        self.theme = None
        self.dark_theme = None
        self.fonts = None
        self.bgcolor = None


def test_brand_orange_and_light_dark_schemes():
    page = FakePage()

    theme.apply_page_theme(page)

    assert theme.BRAND_ORANGE == "#FF4D00"
    assert page.theme.color_scheme.primary == "#FF4D00"
    assert page.dark_theme.color_scheme.primary == "#FF4D00"
    assert page.theme.color_scheme.on_primary == "#FFFFFF"
    assert page.dark_theme.color_scheme.on_primary == "#FFFFFF"
    assert page.theme.color_scheme.surface != page.dark_theme.color_scheme.surface
    assert page.theme.color_scheme.on_surface != page.dark_theme.color_scheme.on_surface
    assert page.bgcolor == ft.Colors.SURFACE_CONTAINER_LOWEST
    assert (
        page.theme.system_overlay_style.system_navigation_bar_color
        == ft.Colors.SURFACE
    )
    assert (
        page.dark_theme.system_overlay_style.status_bar_color
        == ft.Colors.SURFACE_CONTAINER_LOWEST
    )


def test_palette_uses_semantic_tokens_instead_of_resolved_hex():
    colors = theme.palette(FakePage())

    assert colors["bg"] == ft.Colors.SURFACE_CONTAINER_LOWEST
    assert colors["surface"] == ft.Colors.SURFACE_CONTAINER_LOW
    assert colors["text"] == ft.Colors.ON_SURFACE
    assert colors["text_muted"] == ft.Colors.ON_SURFACE_VARIANT
    assert colors["accent"] == ft.Colors.PRIMARY
    assert all(not value.startswith("#") for value in colors.values())


def test_is_dark_uses_system_brightness_when_theme_mode_is_system():
    page = FakePage()
    page.platform_brightness = ft.Brightness.DARK

    assert theme.is_dark(page) is True
    page.platform_brightness = ft.Brightness.LIGHT
    assert theme.is_dark(page) is False


def test_bundled_fonts_cover_chinese_and_status_symbols():
    page = FakePage()
    theme.apply_page_theme(page)

    assert page.fonts[theme.FONT_BODY] == "fonts/DMSans-Regular.ttf"
    assert page.fonts[theme.FONT_DISPLAY] == "fonts/Outfit-Variable.ttf"
    assert page.fonts[theme.FONT_CJK] == "fonts/DroidSansFallbackFull.ttf"
    assert page.fonts[theme.FONT_SYMBOLS] == "fonts/DejaVuSans.ttf"
    assert theme.FONT_CJK in theme.FONT_FALLBACKS
    assert theme.FONT_SYMBOLS in theme.FONT_FALLBACKS
    assert page.theme.text_theme.body_large.font_family_fallback == [
        theme.FONT_CJK,
        theme.FONT_SYMBOLS,
    ]
    display = theme.display_text("同步完成 ✓")
    assert display.font_family_fallback == [
        theme.FONT_CJK,
        theme.FONT_SYMBOLS,
    ]


def test_bundled_font_files_exist_and_are_valid_ttf():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "assets" / "fonts"
    for name in (
        "DMSans-Regular.ttf",
        "DMSans-Medium.ttf",
        "Outfit-Variable.ttf",
        "DroidSansFallbackFull.ttf",
        "DejaVuSans.ttf",
    ):
        path = root / name
        assert path.is_file(), name
        assert path.stat().st_size > 0, name
        assert path.read_bytes()[:4] in {
            b"\x00\x01\x00\x00",
            b"OTTO",
            b"true",
            b"ttcf",
        }, name
