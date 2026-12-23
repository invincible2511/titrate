import pytest


@pytest.fixture(autouse=True)
def isolated_user_folders(tmp_path_factory, monkeypatch):
    # Settings, cache and home always point at temporary folders, so no test reads or changes this machine's Titrate.
    base = tmp_path_factory.mktemp("user")
    for var in ("APPDATA", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(var, str(base / "config"))
    for var in ("LOCALAPPDATA", "XDG_CACHE_HOME"):
        monkeypatch.setenv(var, str(base / "cache"))
    for var in ("HOME", "USERPROFILE"):          # macOS keeps both under the home folder
        monkeypatch.setenv(var, str(base / "home"))
