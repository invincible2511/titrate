import pytest

from titrate.memory import namespaces as ns
from titrate.memory.settings import GLOBAL, safe_name, unsafe_name


@pytest.mark.parametrize("url,key", [
    ("git@github.com:Acme/Widgets.git", "github.com/Acme/Widgets"),
    ("https://github.com/Acme/Widgets.git", "github.com/Acme/Widgets"),
    ("https://user:tok@GitHub.com/Acme/Widgets", "github.com/Acme/Widgets"),
    ("ssh://git@github.com:22/Acme/Widgets.git/", "github.com/Acme/Widgets"),
    ("git@gitlab.example.org:group/sub/repo.git", "gitlab.example.org/group/sub/repo"),
])
def test_remote_key_normalizes(url, key):
    assert ns.remote_key(url) == key


def test_remote_key_drops_credentials(make_cfg, tmp_path):
    assert "tok" not in ns.remote_key("https://user:tok@host/o/r")


def test_project_key_git_remote_then_path(tmp_path, git_repo):
    a = git_repo(tmp_path / "a", "git@github.com:o/a.git")
    b = git_repo(tmp_path / "b", None)
    (a / "sub").mkdir()
    assert ns.project_key(a / "sub") == "github.com/o/a"
    assert ns.project_key(b) == f"path:{b.resolve()}"
    plain = tmp_path / "plain"
    plain.mkdir()
    assert ns.project_key(plain) == f"path:{plain.resolve()}"


def test_resolve_configured_match_and_longest_path(make_cfg, tmp_path, git_repo):
    outer = tmp_path / "ws"
    inner = outer / "inner"
    inner.mkdir(parents=True)
    cfg = make_cfg(f"""
[memory.projects.ws]
match = ["path:{outer}"]
[memory.projects.inner]
match = ["path:{inner}"]
[memory.projects.remote]
match = ["github.com/o/*"]
""")
    assert ns.resolve(cfg, outer) == "ws"
    (inner / "x").mkdir()
    assert ns.resolve(cfg, inner / "x") == "inner"
    r = git_repo(tmp_path / "r", "git@github.com:o/r.git")
    assert ns.resolve(cfg, r) == "remote"
    assert ns.resolve(cfg, None) == GLOBAL
    assert ns.visible(cfg, None) == [GLOBAL]
    assert ns.visible(cfg, outer, ["other"]) == ["ws", GLOBAL, "other"]


def test_project_dir_must_be_absolute_and_exist(make_cfg, tmp_path):
    cfg = make_cfg()
    with pytest.raises(ValueError, match="absolute"):
        ns.resolve(cfg, "relative/dir")
    with pytest.raises(ValueError, match="existing"):
        ns.resolve(cfg, tmp_path / "missing")


def test_specific_match_beats_glob_and_ties_are_errors(make_cfg, tmp_path, git_repo):
    r = git_repo(tmp_path / "r", "git@github.com:o/r.git")
    cfg = make_cfg("""
[memory.projects.all]
match = ["github.com/o/*"]
[memory.projects.exact]
match = ["github.com/o/r"]
""")
    assert ns.resolve(cfg, r) == "exact"
    tie = make_cfg("""
[memory.projects.one]
match = ["github.com/o/*"]
[memory.projects.two]
match = ["github.com/o/?"]
""")
    with pytest.raises(ValueError, match="config error"):
        ns.resolve(tie, r)


@pytest.mark.parametrize("name", ["global", "github.com/o/r", "path:/home/u/proj", ".", "..", "a%2Fb",
                                  "ünïcödé/項目", "x~y", "a b:c"])
def test_safe_name_round_trips(name):
    folder = safe_name(name)
    assert "/" not in folder and folder not in (".", "..") and ":" not in folder
    assert unsafe_name(folder) == name


def test_odd_folders_under_notes_are_reported_not_used(make_cfg, tmp_path):
    cfg = make_cfg()
    (cfg.data_dir / "notes" / "bad%ZZ").mkdir(parents=True)
    (cfg.data_dir / "notes" / "Upper%2fcase").mkdir()
    names, odd = cfg.all_namespaces()
    assert names == [GLOBAL] and len(odd) == 2


@pytest.mark.parametrize("remote", ["git@..", "git@.", "git@", "global", "git@host:./..", "https://host/"])
def test_unusable_remote_falls_back_to_path(tmp_path, remote, git_repo):
    r = git_repo(tmp_path / "r", remote)
    assert ns.project_key(r) == f"path:{r.resolve()}"
