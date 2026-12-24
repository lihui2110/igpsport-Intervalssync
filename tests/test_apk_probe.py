from __future__ import annotations

import importlib.util
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / ".github/scripts/apk_probe.py"


def _load_probe():
    spec = importlib.util.spec_from_file_location("apk_probe_for_test", PROBE)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _minimal_apk(tmp_path: Path) -> Path:
    app_zip = tmp_path / "app.zip"
    with zipfile.ZipFile(app_zip, "w") as app:
        app.writestr("assets/fonts/test.ttf", b"test-font")
        app.writestr("main.pyc", b"python")
    apk = tmp_path / "test.apk"
    with zipfile.ZipFile(apk, "w") as archive:
        archive.write(app_zip, "assets/app.zip")
    return apk


def test_apk_probe_checks_required_font_assets(tmp_path):
    module = _load_probe()
    apk = _minimal_apk(tmp_path)

    present = module.probe(
        apk, required_assets=["assets/fonts/test.ttf"]
    )
    assert present["app_zip"]["missing_assets"] == []

    missing = module.probe(
        apk, required_assets=["assets/fonts/missing.ttf"]
    )
    assert missing["app_zip"]["missing_assets"] == [
        "assets/fonts/missing.ttf"
    ]


def test_apk_probe_cli_fails_when_font_is_missing(tmp_path):
    apk = _minimal_apk(tmp_path)
    ok = subprocess.run(
        [
            sys.executable,
            str(PROBE),
            str(apk),
            "--expect-asset",
            "assets/fonts/test.ttf",
        ],
        capture_output=True,
        text=True,
    )
    assert ok.returncode == 0

    missing = subprocess.run(
        [
            sys.executable,
            str(PROBE),
            str(apk),
            "--expect-asset",
            "assets/fonts/missing.ttf",
        ],
        capture_output=True,
        text=True,
    )
    assert missing.returncode != 0
    assert "missing required asset" in missing.stderr
