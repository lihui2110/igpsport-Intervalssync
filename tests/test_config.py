"""Tests for non-secret config persistence and legacy compatibility."""

from __future__ import annotations

import json

from intervalssync.gui import config as config_module


def test_defaults():
    cfg = config_module.AppConfig()
    assert cfg.igp_user == ""
    assert cfg.igp_region == "international"
    assert cfg.max_activities == 5
    assert cfg.delete_after_upload is True
    assert cfg.force_resync is False
    assert cfg.activity_type == ""
    assert cfg.max_activities == 5
    assert cfg.uploaded_activities == {}
    assert cfg.uploaded_workouts == {}
    assert cfg.workout_days_ahead == 1
    assert cfg.xoss_uploaded_activities == {}
    assert cfg.xoss_activity_windows == {}
    assert cfg.xoss_sync_days == 365
    assert not hasattr(cfg, "enable_bryton")
    assert not hasattr(cfg, "upload_dropbox")
    assert not hasattr(cfg, "lifetime_activities_uploaded")


def test_save_and_load_roundtrip(tmp_path, monkeypatch):
    path = tmp_path / "config.json"
    monkeypatch.setattr(config_module, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config_module, "CONFIG_PATH", path)

    cfg = config_module.AppConfig(
        igp_user="me@example.com",
        igp_region="china",
        max_activities=3,
        activity_type="GravelRide",
        delete_after_upload=False,
        force_resync=True,
        uploaded_activities={"123": "existing-activity"},
        uploaded_workouts={"event-1": 101},
        workout_days_ahead=4,
    )
    config_module.save(cfg)
    assert path.exists()

    loaded = config_module.load()
    assert loaded.igp_user == "me@example.com"
    assert loaded.igp_region == "china"
    assert loaded.max_activities == 3
    assert loaded.activity_type == "GravelRide"
    assert loaded.delete_after_upload is False
    assert loaded.force_resync is True
    assert loaded.uploaded_activities == {"123": "existing-activity"}
    assert loaded.uploaded_workouts == {"event-1": 101}
    assert loaded.workout_days_ahead == 4


def test_load_ignores_removed_keys_and_save_preserves_them(tmp_path, monkeypatch):
    path = tmp_path / "config.json"
    legacy = {
        "enable_igpsport": False,
        "enable_bryton": True,
        "bryton_user": "rider@example.com",
        "bryton_region": "china",
        "upload_dropbox": True,
        "dropbox_folder": "/legacy-fit",
        "dropbox_date_filenames": False,
        "uploaded_bryton_workouts": {"event-2": "file-a"},
        "profile_sync_check_on_launch": False,
        "profile_sync_declined_fingerprint": "legacy",
        "save_to_downloads": True,
        "lifetime_activities_uploaded": 7,
        "celebrated_milestones": [5],
        "stats_seeded": True,
        "activity_source": "bryton",
        "igp_user": "legacy@example.com",
        "max_activities": 9,
        "uploaded_activities": {"123": "activity-1"},
        "uploaded_workouts": {"event-1": 101},
    }
    path.write_text(json.dumps(legacy), encoding="utf-8")
    monkeypatch.setattr(config_module, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config_module, "CONFIG_PATH", path)

    loaded = config_module.load()
    assert loaded.igp_user == "legacy@example.com"
    assert loaded.max_activities == 9
    assert loaded.uploaded_activities == {"123": "activity-1"}
    assert loaded.uploaded_workouts == {"event-1": 101}
    assert not hasattr(loaded, "enable_bryton")

    config_module.save(loaded)
    saved = json.loads(path.read_text(encoding="utf-8"))
    for key, value in legacy.items():
        assert saved[key] == value, key


def test_load_handles_old_config_without_activity_maps(tmp_path, monkeypatch):
    path = tmp_path / "config.json"
    path.write_text('{"igp_user": "legacy@example.com"}', encoding="utf-8")
    monkeypatch.setattr(config_module, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config_module, "CONFIG_PATH", path)

    loaded = config_module.load()
    assert loaded.igp_user == "legacy@example.com"
    assert loaded.uploaded_activities == {}
    assert loaded.uploaded_workouts == {}
    assert loaded.xoss_uploaded_activities == {}
    assert loaded.xoss_activity_windows == {}


def test_save_ignores_corrupt_existing_json(tmp_path, monkeypatch):
    path = tmp_path / "config.json"
    path.write_text("not-json", encoding="utf-8")
    monkeypatch.setattr(config_module, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config_module, "CONFIG_PATH", path)

    cfg = config_module.AppConfig(igp_user="me@example.com")
    config_module.save(cfg)
    assert json.loads(path.read_text(encoding="utf-8"))["igp_user"] == "me@example.com"


def test_xoss_maps_roundtrip_without_changing_existing_fields(
    tmp_path, monkeypatch
):
    path = tmp_path / "config.json"
    monkeypatch.setattr(config_module, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config_module, "CONFIG_PATH", path)
    cfg = config_module.AppConfig(
        igp_user="rider@example.com",
        uploaded_activities={"1": "icu-igp"},
        xoss_uploaded_activities={"42": "icu-xoss"},
        xoss_activity_windows={"42": [1798000000.0, 1800000000.0]},
        xoss_sync_days=90,
    )
    config_module.save(cfg)
    loaded = config_module.load()
    assert loaded.uploaded_activities == {"1": "icu-igp"}
    assert loaded.xoss_uploaded_activities == {"42": "icu-xoss"}
    assert loaded.xoss_activity_windows == {
        "42": [1798000000.0, 1800000000.0]
    }
    assert loaded.xoss_sync_days == 90
