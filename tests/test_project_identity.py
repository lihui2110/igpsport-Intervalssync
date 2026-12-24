"""Validate the minimal branding, build identity and removed-feature cleanup."""

from __future__ import annotations

import tomllib
from pathlib import Path

from intervalssync import __version__
from intervalssync.gui import app
from intervalssync.gui import config as config_module

ROOT = Path(__file__).resolve().parents[1]


def _pyproject() -> dict:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def test_branding_package_and_artifact_identity():
    data = _pyproject()
    project = data["project"]
    flet = data["tool"]["flet"]

    assert project["version"] == "1.2.0"
    assert project["description"] == "iGPSPORT 与 intervals.icu 双向同步助手"
    assert flet["product"] == "iGPSPORT同步助手"
    assert flet["artifact"] == "iGPSPORT同步助手"
    assert flet["bundle_id"] == "app.intervalssync.igpsport"
    assert app.APP_TITLE == "iGPSPORT同步助手"
    assert app.APP_SUBTITLE == "iGPSPORT ↔ Intervals.icu"
    assert __version__ == "1.2.0"

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "1.2.0" in readme
    assert "app.intervalssync.igpsport" in readme
    assert "https://github.com/lihui2110/igpsport-Intervalssync" in readme
    assert "非官方第三方工具" in readme
    assert "固定高度同步日志" in readme
    assert "igpsport-Intervalssync-1.2.0-arm64.apk" in readme
    assert "最新日志优先" not in readme
    assert "https://github.com/lihui2110/intervalssync/releases" not in readme


def test_android_permissions_are_minimal():
    permissions = _pyproject()["tool"]["flet"]["android"]["permission"]
    assert permissions == {"android.permission.INTERNET": True}


def test_arm64_legacy_clean_build_config_is_preserved():
    flet = _pyproject()["tool"]["flet"]
    assert flet["android"]["target_arch"] == ["arm64-v8a"]
    exclude = set(flet["android"]["app"]["exclude"])
    assert {".venv", ".git", ".github", "tests", "docs"} <= exclude

    template = (
        ROOT
        / ".github/flet-build-template-legacy-0861"
        / "{{cookiecutter.out_dir}}"
        / "android/app/build.gradle.kts"
    )
    assert template.exists()
    assert "useLegacyPackaging = true" in template.read_text(encoding="utf-8")

    workflow = (
        ROOT / ".github/workflows/android-build-release.yml"
    ).read_text(encoding="utf-8")
    assert "extra-args: --template .github/flet-build-template-legacy-0861" in workflow
    assert "apk_probe.py" in workflow
    assert "--expect-abi arm64-v8a" in workflow
    assert "--expect-so-mode deflated" in workflow
    assert "--expect-clean" in workflow


def test_removed_dependencies_are_gone():
    dependencies = _pyproject()["project"]["dependencies"]
    joined = "\n".join(dependencies).lower()
    for removed in (
        "dropbox",
        "flet-permission-handler",
        "garmin-fit-sdk",
        "websocket-client",
    ):
        assert removed not in joined
    assert any(dep.startswith("flet==") for dep in dependencies)
    assert not any(dep.startswith("flet-permission") for dep in dependencies)


def test_removed_modules_are_deleted():
    removed_paths = (
        "src/intervalssync/bryton",
        "src/intervalssync/dropbox_client.py",
        "src/intervalssync/gui/support_gamification.py",
        "src/intervalssync/gui/update_check.py",
        "src/intervalssync/gui/profile_sync_ui.py",
        "src/intervalssync/igpsport/profile_sync.py",
        "src/intervalssync/igpsport/interval_info.py",
        "src/intervalssync/igpsport/zone_map.py",
    )
    for relative in removed_paths:
        assert not (ROOT / relative).exists(), relative


def test_gui_config_no_longer_exposes_removed_integration_fields():
    fields = config_module.AppConfig.__annotations__
    assert "enable_bryton" not in fields
    assert "enable_igpsport" not in fields
    assert "upload_dropbox" not in fields
    assert "profile_sync_check_on_launch" not in fields
    assert "lifetime_activities_uploaded" not in fields


def test_source_has_no_sponsor_gamification_or_removed_integration_ui():
    forbidden = (
        "Bryton",
        "Dropbox",
        "support_gamification",
        "update_check",
        "profile_sync_ui",
        "profile_sync",
        "flet_permission_handler",
        "Ko-fi",
        "支持开发",
        "赞助",
        "打赏",
        "成就",
        "里程碑",
        "LIFETIME SYNCS",
    )
    for path in (ROOT / "src").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        for term in forbidden:
            assert term not in text, f"{term!r} found in {path}"


def test_app_has_no_about_or_update_entry_points():
    text = (ROOT / "src/intervalssync/gui/app.py").read_text(encoding="utf-8")
    assert "show_about" not in text
    assert "check_for_update" not in text
    assert "Support" not in text
    assert "Ko-fi" not in text


def test_no_sponsor_config_or_obsolete_screenshots_remain():
    assert not (ROOT / ".github/FUNDING.yml").exists()
    assert not (ROOT / "docs/img").exists()


def test_android_workflow_builds_on_main_and_publishes_only_version_tags():
    workflow = (
        ROOT / ".github/workflows/android-build-release.yml"
    ).read_text(encoding="utf-8")
    assert "workflow_dispatch:" in workflow
    assert "branches:" in workflow
    assert "main" in workflow
    assert 'tags:' in workflow
    assert '"v*"' in workflow
    assert "startsWith(github.ref, 'refs/tags/v')" in workflow
    assert "flet-dev/flet-build-action@v1" in workflow
    assert "app.intervalssync.igpsport" in workflow
    assert "iGPSPORT同步助手" in workflow
    assert "versionName" in workflow
    assert "intervalssync-android-apk" in workflow
    assert "uv run pytest -q" in workflow
    assert "gh release create" in workflow
    assert "gh release upload" in workflow
    assert "--draft" in workflow
    assert "--prerelease" not in workflow
    assert "feature/new-ui-rebrand" not in workflow
    assert "KEYSTORE_BASE64" in workflow
    assert "secrets.KEYSTORE_PASSWORD" in workflow
    assert "secrets.KEY_ALIAS" in workflow
    assert "secrets.KEY_PASSWORD" in workflow
    assert "refusing to overwrite" in workflow
    assert "RELEASE_CERT_SHA256" in workflow
    assert "versionCode" in workflow
    assert "steps.version.outputs.code" in workflow
    assert "intervalssync-android-apk-${{ steps.signing.outputs.mode }}" in workflow
    assert "intervalssync-android-apk-stable" in workflow
    assert "Refuse debug-signed release" in workflow
    assert "Signing certificate SHA-256 mismatch" in workflow
    assert "Refusing to publish a debug-signed release" in workflow
    assert "needs.build-apk.outputs.signing != 'stable'" in workflow

    # The old fork's tag workflow would otherwise publish a second, desktop /
    # Python release for the same tag and use the legacy signing secret names.
    assert not (ROOT / ".github/workflows/build-android-apk.yml").exists()
    assert not (ROOT / ".github/workflows/release.yml").exists()


def test_legacy_android_package_has_no_runtime_or_build_references():
    legacy_package = "com.lihui2110." + "intervalssync"
    paths = [
        ROOT / "pyproject.toml",
        ROOT / "uv.lock",
        * (ROOT / "src").rglob("*.py"),
        * (ROOT / "tests").rglob("*.py"),
        * (ROOT / ".github/workflows").glob("*.yml"),
    ]
    for path in paths:
        assert legacy_package not in path.read_text(encoding="utf-8"), path


def test_license_is_retained():
    license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "MIT License" in license_text
    assert "Copyright (c) 2026 Jorge Silva" in license_text

    notice = (ROOT / "NOTICE").read_text(encoding="utf-8")
    assert "jorge-huxley/intervalssync" in notice
    assert "Copyright (c) 2026 Jorge Silva" in notice


def test_android_version_code_is_monotonic_for_upgrades():
    from intervalssync.versioning import android_version_code

    assert android_version_code("1.2.0") == 10200
    assert android_version_code("1.2.0") > 7  # old preview build
    assert android_version_code("1.2.0") > 3  # v1.1.0 release
    assert android_version_code("1.3.0") > android_version_code("1.2.0")
    for invalid in ("1.2", "1.2.0rc1", "x.y.z"):
        try:
            android_version_code(invalid)
        except ValueError:
            pass
        else:
            raise AssertionError(invalid)
