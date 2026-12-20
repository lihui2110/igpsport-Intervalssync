"""Verify the new diagonal circular-arrow brand icon and Android adaptive setup."""

from __future__ import annotations

import struct
import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / ".github/flet-build-template-legacy-0861/{{cookiecutter.out_dir}}"
RES = TEMPLATE / "android/app/src/main/res"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _png_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    assert data[:8] == PNG_SIGNATURE, path
    return struct.unpack(">II", data[16:24])


def test_brand_icon_is_orange_with_white_diagonal_arrows():
    svg = (ROOT / "assets/icon.svg").read_text(encoding="utf-8")

    assert "#FF4D00" in svg
    assert "#FFFFFF" in svg
    # The mark is authored as two circular arcs plus two arrowheads, rotated
    # 45 degrees so the arrows point diagonally. It is not an embedded raster
    # or the previous iGPSPORT location/heartbeat drawing.
    assert svg.count(" A26 26 ") == 2
    assert svg.count('stroke-width="10"') == 1
    assert 'rotate(45 54 54)' in svg
    assert 'scale(0.96)' in svg
    assert svg.count(" Z\"") == 2
    assert "<image" not in svg

    assert _png_size(ROOT / "assets/icon.png") == (1024, 1024)
    assert (
        ROOT / "assets/icon.png"
    ).read_bytes() == (TEMPLATE / "images/icon.png").read_bytes()
    assert _png_size(TEMPLATE / "images/favicon.png") == (256, 256)


def test_icon_foreground_fits_android_adaptive_safe_zone():
    svg = (ROOT / "assets/icon.svg").read_text(encoding="utf-8")
    # Arc centreline radius (26) plus half the 10dp stroke.
    max_radius = 26 + 5
    # The two arrowheads are the only paths with L segments. Their farthest
    # vertices must fit, after the 0.96 group scale, in the 33dp radius of the
    # 66dp Android adaptive-icon safe circle.
    for x, y in re.findall(r"L([\d.]+) ([\d.]+)", svg):
        max_radius = max(
            max_radius,
            math.hypot(float(x) - 54, float(y) - 54),
        )
    assert max_radius * 0.96 <= 33
    assert max_radius * 0.96 >= 31


def test_android_legacy_and_round_launcher_densities_are_complete():
    densities = {
        "mdpi": 48,
        "hdpi": 72,
        "xhdpi": 96,
        "xxhdpi": 144,
        "xxxhdpi": 192,
    }
    for density, expected_size in densities.items():
        for name in ("ic_launcher.png", "ic_launcher_round.png"):
            assert _png_size(RES / f"mipmap-{density}" / name) == (
                expected_size,
                expected_size,
            )


def test_android_adaptive_icon_has_monochrome_layer():
    for name in ("ic_launcher.xml", "ic_launcher_round.xml"):
        adaptive = (RES / "mipmap-anydpi-v26" / name).read_text(
            encoding="utf-8"
        )
        assert "<adaptive-icon" in adaptive
        assert "@color/ic_launcher_background" in adaptive
        assert "@drawable/ic_launcher_foreground" in adaptive
        assert "<monochrome" in adaptive
        assert "@drawable/ic_launcher_monochrome" in adaptive

    colors = (RES / "values/colors.xml").read_text(encoding="utf-8")
    assert '#FF4D00' in colors
    for name in (
        "ic_launcher_foreground.xml",
        "ic_launcher_monochrome.xml",
    ):
        vector = (RES / "drawable" / name).read_text(encoding="utf-8")
        assert "<vector" in vector
        assert 'android:strokeColor="#FFFFFF"' in vector
        assert 'android:fillColor="#FFFFFF"' in vector
        assert 'android:rotation="45"' in vector
        assert 'android:scaleX="0.96"' in vector
        assert 'android:strokeWidth="10"' in vector
        assert 'android:strokeLineCap="round"' in vector


def test_flet_does_not_overwrite_checked_in_android_launcher_icons():
    pubspec = (TEMPLATE / "pubspec.yaml").read_text(encoding="utf-8")
    assert "android: false" in pubspec
    assert "adaptive_icon_background: '#FF4D00'" in pubspec

    manifest = (
        TEMPLATE / "android/app/src/main/AndroidManifest.xml"
    ).read_text(encoding="utf-8")
    assert 'android:icon="@mipmap/ic_launcher"' in manifest
    assert 'android:roundIcon="@mipmap/ic_launcher_round"' in manifest
