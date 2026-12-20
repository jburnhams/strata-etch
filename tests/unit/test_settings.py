import os

import pytest

from etch import settings


def test_defaults_and_environment_overrides(monkeypatch: pytest.MonkeyPatch):
    assert settings.default_look() == "noto"
    monkeypatch.setenv("ETCH_DEFAULT_LOOK", "  lucide  ")
    assert settings.default_look() == "lucide"


def test_save_and_reset_in_the_settings_file():
    assert settings.SETTINGS.load() == {}
    assert settings.SETTINGS.save({"default_look": "lucide"}) == {"default_look": "lucide"}
    assert settings.default_look() == "lucide"
    assert os.path.isfile(os.path.join(settings.SETTINGS.home(), "settings.json"))
    assert "default_look" not in settings.SETTINGS.save({"default_look": None})
    assert settings.default_look() == "noto"
    with pytest.raises(ValueError, match="default_look"):
        settings.SETTINGS.save({"default_look": "   "})
