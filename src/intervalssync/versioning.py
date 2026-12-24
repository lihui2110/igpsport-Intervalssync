"""Deterministic Android version codes.

The Android versionCode must strictly increase for every release while the
versionName follows the project version. Using major/minor/patch directly (not
the CI run number) makes the upgrade order explicit and reproducible:

    1.2.0 -> 1*10000 + 2*100 + 0 = 10200

This is greater than both the v1.1.0 release (versionCode 3) and the old
preview build (versionCode 7), and it keeps increasing for future releases.
"""

from __future__ import annotations


def android_version_code(version: str) -> int:
    parts = version.split(".")
    if len(parts) != 3 or any(not part.isdigit() for part in parts):
        raise ValueError(
            f"Version {version!r} must have the form major.minor.patch"
        )
    major, minor, patch = (int(part) for part in parts)
    if major > 2000 or minor > 99 or patch > 99:
        raise ValueError(
            f"Version {version!r} is outside the supported versionCode range"
        )
    code = major * 10_000 + minor * 100 + patch
    if code <= 0 or code > 2_100_000_000:
        raise ValueError(f"Version {version!r} produces an invalid versionCode")
    return code
