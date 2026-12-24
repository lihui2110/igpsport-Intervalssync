from __future__ import annotations

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/android-build-release.yml"


def _signing_script() -> str:
    lines = WORKFLOW.read_text(encoding="utf-8").splitlines()
    start = next(
        index
        for index, line in enumerate(lines)
        if line.strip() == "- name: Configure APK signing"
    )
    run_index = next(
        index
        for index in range(start, len(lines))
        if lines[index].strip() == "run: |"
    )
    script_lines: list[str] = []
    for line in lines[run_index + 1 :]:
        if line.startswith("      - "):
            break
        if line.startswith("          "):
            script_lines.append(line[10:])
        elif not line.strip():
            script_lines.append("")
    return "\n".join(script_lines)


def _run_signing(tmp_path: Path, **overrides: str):
    script = tmp_path / "signing.sh"
    script.write_text(_signing_script(), encoding="utf-8")
    env = os.environ.copy()
    env.update(
        {
            "GITHUB_REF": "refs/heads/feature/layout-xoss-v1.2",
            "GITHUB_OUTPUT": str(tmp_path / "github-output.txt"),
            "GITHUB_ENV": str(tmp_path / "github-env.txt"),
            "GITHUB_STEP_SUMMARY": str(tmp_path / "summary.md"),
            "RUNNER_TEMP": str(tmp_path / "runner-temp"),
            "KEYSTORE_BASE64": "",
            "KEYSTORE_PASSWORD": "",
            "KEY_ALIAS": "",
            "KEY_PASSWORD": "",
            "RELEASE_CERT_SHA256": "",
        }
    )
    env.update(overrides)
    (tmp_path / "runner-temp").mkdir(exist_ok=True)
    return subprocess.run(
        ["bash", str(script)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
    )


def test_tag_release_without_original_keystore_fails(tmp_path):
    result = _run_signing(tmp_path, GITHUB_REF="refs/tags/v1.2.0")
    assert result.returncode != 0
    assert "Release tags require the original KEYSTORE_BASE64" in (
        result.stdout + result.stderr
    )
    assert not (tmp_path / "signing-mode.txt").exists()


def test_manual_build_without_secrets_is_explicit_debug_test(tmp_path):
    result = _run_signing(tmp_path)
    assert result.returncode == 0
    assert (tmp_path / "signing-mode.txt").read_text().strip() == "debug"
    output = (tmp_path / "github-output.txt").read_text()
    assert "mode=debug" in output


def test_stable_secret_without_original_certificate_fails(tmp_path):
    result = _run_signing(
        tmp_path,
        GITHUB_REF="refs/tags/v1.2.0",
        KEYSTORE_BASE64="ZmFrZQ==",
        KEYSTORE_PASSWORD="password",
        KEY_ALIAS="alias",
        KEY_PASSWORD="password",
    )
    assert result.returncode != 0
    assert "RELEASE_CERT_SHA256 is required" in (result.stdout + result.stderr)


def test_tag_with_original_material_is_marked_stable(tmp_path):
    result = _run_signing(
        tmp_path,
        GITHUB_REF="refs/tags/v1.2.0",
        KEYSTORE_BASE64="ZmFrZQ==",
        KEYSTORE_PASSWORD="password",
        KEY_ALIAS="alias",
        KEY_PASSWORD="password",
        RELEASE_CERT_SHA256="a" * 64,
    )
    assert result.returncode == 0
    assert (tmp_path / "signing-mode.txt").read_text().strip() == "stable"
    assert "mode=stable" in (tmp_path / "github-output.txt").read_text()
    assert (tmp_path / "runner-temp" / "release.jks").read_bytes() == b"fake"
