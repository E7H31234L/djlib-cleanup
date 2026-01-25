from pathlib import Path

from scripts.file_organizer.config_loader import default_config_path, load_file_organizer_config


def test_config_auto_generation(tmp_path, monkeypatch):
    project_root = tmp_path / "djlib-cleanup"
    monkeypatch.setenv("PROJECT_ROOT", str(project_root))

    config_path = default_config_path()
    assert not config_path.exists()

    config = load_file_organizer_config(config_path)
    assert config_path.exists()
    assert "settings" in config
    assert "preserve_tags" in config
