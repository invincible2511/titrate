import subprocess
from pathlib import Path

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


@pytest.fixture(autouse=True)
def no_index_at_setup(monkeypatch):
    """Setup asks the installed command to build its index; in a test that could be this machine's own Titrate."""
    from titrate import router

    monkeypatch.setattr(router, "prepare", lambda exe: None)


@pytest.fixture
def git_repo():
    def make(path: Path, remote: str | None) -> Path:
        path.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "init", "-q", str(path)], check=True)
        if remote:
            subprocess.run(["git", "-C", str(path), "remote", "add", "origin", remote], check=True)
        return path

    return make


@pytest.fixture
def make_cfg(tmp_path):
    """Memory settings in the (temporary) titrate.toml, turned on; extra adds [memory.projects.<name>] tables.
    Every string becomes a TOML literal string, so Windows paths need no escaping."""
    from second_brain import settings

    from titrate.config import settings_path

    def make(extra: str = "", backup: bool = True, enabled: bool = True) -> settings.Config:
        text = (f"[memory]\nenabled = {'true' if enabled else 'false'}\ndata_dir = '{tmp_path / 'data'}'\n"
                "refresh_seconds = 0\nmin_free_gb = 0\nwarn_free_gb = 0\n")
        if backup:
            (tmp_path / "backup").mkdir(exist_ok=True)
            text += f"backup_dir = '{tmp_path / 'backup'}'\n"
        settings_path().parent.mkdir(parents=True, exist_ok=True)
        settings_path().write_text(text + extra.replace('"', "'"), encoding="utf-8")
        return settings.load()

    return make


@pytest.fixture
def store_for(make_cfg):
    from second_brain.store import Store

    opened = []

    def open_(cfg=None, **kw):
        s = Store(cfg or make_cfg(), **kw)
        opened.append(s)
        return s

    yield open_
    for s in opened:
        try:
            s.close()
        except Exception:
            pass


@pytest.fixture(autouse=True)
def fresh_project_checks(monkeypatch):
    # tests change owners, homes and settings between calls; the hook's short memory of checks must not hide that
    from second_brain import project

    monkeypatch.setattr(project, "VERDICT_SECONDS", 0)
