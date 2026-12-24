import os
import re
import sys

import pytest

from titrate import cli
from titrate.config import settings_path
from titrate.memory import settings as cfgmod
from titrate.memory.api import Memory
from titrate.memory.settings import GLOBAL, Exclude, glob_regex
from titrate.memory.store import ExcludedError, Store, drill

no_modes = pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="no POSIX file modes to enforce")


def memory_on(cfg, store):
    mem = Memory.__new__(Memory)
    mem.cfg, mem.store = cfg, store
    return mem

LIVE_LIKE = '["**/memory-backup-*/**", "**/backup-*/**", "**/*.before-review*", "**/drafts/**", "**/orig/**"]'


def note(p, text="wombat"):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(f"# {p.stem}\n{text}\n")
    return p


def paths(store, ns=GLOBAL):
    return sorted(r[0] for r in store.db.execute("SELECT path FROM notes WHERE ns = ?", (ns,)))


def corpus(root):
    keep = [note(root / "real.md"), note(root / "ops" / "runbook.md"), note(root / "ops" / "draft-notes.md"),
            note(root / "backups.md")]
    drop = [note(root / "batch1" / "memory-backup-20261121" / "copy.md"),
            note(root / "batch1" / "memory-backup-20261121" / "merged-away" / "old.md"),
            note(root / "review" / "draft" / "backup-20261121" / "skill" / "SKILL.md"),
            note(root / "coord" / "deliver.SKILL.before-review.md"),
            note(root / "e2e" / "drafts" / "pr.md"),
            note(root / "e2e" / "drafts" / "orig" / "pr.md"),
            note(root / "x" / "orig" / "y.md")]
    return keep, drop


def test_excluded_files_are_never_indexed(tmp_path, make_cfg, store_for):
    keep, drop = corpus(tmp_path / "src")
    cfg = make_cfg(f'[memory.projects.global]\nsources = ["{tmp_path / "src"}"]\nexclude = {LIVE_LIKE}\n')
    s = store_for(cfg)
    assert s.refresh(force=True)["added"] == len(keep)
    assert paths(s) == sorted(map(str, keep))
    assert {h["title"] for h in s.search("wombat", [GLOBAL], limit=50)} == {p.stem for p in keep}


def test_refresh_drops_rows_of_newly_excluded_files(tmp_path, make_cfg, store_for):
    keep, drop = corpus(tmp_path / "src")
    s = store_for(make_cfg(f'[memory.projects.global]\nsources = ["{tmp_path / "src"}"]\n'))
    s.refresh(force=True)
    assert len(paths(s)) == len(keep) + len(drop)
    s.close()
    s = store_for(make_cfg(f'[memory.projects.global]\nsources = ["{tmp_path / "src"}"]\nexclude = {LIVE_LIKE}\n'))
    r = s.refresh(force=True)
    assert r["removed"] == len(drop) and r["warnings"] == 0
    assert paths(s) == sorted(map(str, keep))


@no_modes
def test_excluded_rows_go_even_when_part_of_the_source_cannot_be_listed(tmp_path, make_cfg, store_for):
    src = tmp_path / "src"
    old = note(src / "drafts" / "d.md")
    locked = note(src / "locked" / "n.md")
    s = store_for(make_cfg(f'[memory.projects.global]\nsources = ["{src}"]\n'))
    s.refresh(force=True)
    s.close()
    s = store_for(make_cfg(f'[memory.projects.global]\nsources = ["{src}"]\nexclude = ["**/drafts/**"]\n'))
    locked.parent.chmod(0)
    try:
        r = s.refresh(force=True)
    finally:
        locked.parent.chmod(0o755)
    assert r["warnings"] >= 1  # the unlistable folder still keeps its row and warns
    assert paths(s) == [str(locked)] and str(old) not in paths(s)


def test_excluded_paths_are_not_reported_in_status(tmp_path, make_cfg, store_for):
    data_notes = tmp_path / "data" / "notes"
    note(data_notes / "loose-backup.md")
    note(data_notes / "backup.copy" / "n.md")  # a folder that is not a namespace name
    src = tmp_path / "src"
    note(src / "real.md")
    byte_names = sys.platform == "linux"  # Windows and macOS refuse names that are not UTF-8
    if byte_names:
        bad = os.fsencode(src / "drafts") + b"/caf\xe9.md"
        os.makedirs(os.path.dirname(bad))
        with open(bad, "w") as f:
            f.write("# x\n")
    base = f'[memory.projects.global]\nsources = ["{src}"]\n'
    s = store_for(make_cfg(base))
    s.refresh(force=True)
    before = [w for _, w in s.index_warnings]
    assert any("loose-backup.md" in w for w in before) and any("backup.copy" in w for w in before)
    assert any("not valid UTF-8" in w for w in before) or not byte_names
    s.close()

    cfg = make_cfg(base + f'exclude = ["**/drafts/**", "{data_notes}/loose-*.md", "{data_notes}/backup.copy/**"]\n')
    s = store_for(cfg)
    s.refresh(force=True)
    assert s.index_warnings == []
    assert memory_on(cfg, s).status()["index_warnings"] == []
    _, odd, complete, stranded = cfg.namespace_scan(find_stranded=True)
    assert odd == [] and complete
    # not indexed is not backed up: backup still names notes nothing copies
    assert sorted(stranded) == sorted([str(data_notes / "backup.copy"), str(data_notes / "loose-backup.md")])
    assert not s.backup()["ok"]


def test_excluded_files_are_still_backed_up_and_drilled(tmp_path, make_cfg, store_for):
    src = tmp_path / "src"
    note(src / "real.md")
    draft = note(src / "drafts" / "d.md")
    cfg = make_cfg(f'[memory.projects.global]\nsources = ["{src}"]\nexclude = ["**/drafts/**"]\n')
    s = store_for(cfg)
    os.utime(draft, (1, 1))  # older than the backup, so the drill checks it against the snapshot
    b = s.backup()
    assert b["ok"] and paths(s) == [str(src / "real.md")]
    copy = cfg.backup_dir / "notes" / "global" / cfgmod.source_key(src) / "drafts" / "d.md"
    assert copy.read_text() == draft.read_text()
    d = drill(cfg)
    assert d["ok"], d["problems"]  # not in the snapshot is expected for an excluded file
    copy.write_text("rotten\n")
    os.utime(copy, (1, 1))
    assert any("differ" in p for p in drill(cfg)["problems"])


def test_write_into_an_excluded_path_is_refused(tmp_path, make_cfg, store_for):
    wd = tmp_path / "proj" / "drafts"
    wd.mkdir(parents=True)
    cfg = make_cfg(f'[memory.projects.global]\nwrite_dir = "{wd}"\nexclude = ["{wd.parent}/drafts/"]\n')
    s = store_for(cfg)
    with pytest.raises(ExcludedError, match=re.escape(f"exclude glob '{wd.as_posix()}/**' of project 'global'")):
        s.write(GLOBAL, "Real note", "wombat", {})
    assert list(wd.iterdir()) == []
    assert not (cfg.backup_dir / "notes").exists()

    s.close()  # a relative glob sees only the path below write_dir, so the note is indexed and the write goes ahead
    cfg = make_cfg(f'[memory.projects.global]\nwrite_dir = "{wd}"\nexclude = ["**/drafts/**"]\n')
    s = store_for(cfg)
    assert s.search("wombat", [GLOBAL]) == [] and s.write(GLOBAL, "Real note", "wombat", {})["path"]
    assert len(s.search("wombat", [GLOBAL])) == 1

    cfg = make_cfg('[memory.projects.global]\nexclude = ["**/*-wip.md"]\n')
    s.close()
    s = store_for(cfg)
    with pytest.raises(ExcludedError):
        s.write(GLOBAL, "Plan WIP", "wombat", {})
    folder = cfg.write_dir(GLOBAL)
    assert not folder.exists() or list(folder.iterdir()) == []
    assert s.write(GLOBAL, "Plan final", "wombat", {})["path"].endswith("-plan-final.md")

    with pytest.raises(ExcludedError, match="never be indexed"):
        memory_on(cfg, s).write("Plan WIP", "x", global_note=True)


def test_numbered_name_that_becomes_excluded_is_refused(tmp_path, make_cfg, store_for):
    cfg = make_cfg('[memory.projects.global]\nexclude = ["**/*-2.md"]\n')
    s = store_for(cfg)
    s.write(GLOBAL, "Same", "one", {})
    with pytest.raises(ExcludedError):
        s.write(GLOBAL, "Same", "two", {})
    assert len(list(cfg.write_dir(GLOBAL).iterdir())) == 1  # no temp file or half note left


def test_relative_and_absolute_matching(tmp_path, make_cfg, store_for):
    a, b = tmp_path / "a", tmp_path / "b"
    rel_top = note(a / "scratch" / "n.md")          # 'scratch/**' is relative: only at a source root
    rel_deep = note(a / "x" / "scratch" / "n.md")
    abs_hit = note(b / "keep" / "sub" / "n.md")     # absolute glob names one folder of one source
    abs_miss = note(a / "keep" / "sub" / "n.md")
    one_part = note(a / "top.md")                   # '*.md' is relative and never crosses a '/'
    deeper = note(a / "x" / "deeper.md")
    file_src = note(tmp_path / "single.md")         # a file source matches by its name
    cfg = make_cfg(f'[memory.projects.global]\nsources = ["{a}", "{b}", "{file_src}"]\n'
                   f'exclude = ["scratch/**", "{b}/keep/**", "*.md"]\n')
    s = store_for(cfg)
    s.refresh(force=True)
    got = paths(s)
    assert str(rel_deep) in got and str(abs_miss) in got and str(deeper) in got
    for p in (rel_top, abs_hit, one_part, file_src):
        assert str(p) not in got


@pytest.mark.parametrize("glob,path,hit", [
    ("**/drafts/**", "drafts/a.md", True),
    ("**/drafts/**", "x/y/drafts/z/a.md", True),
    ("**/drafts/**", "/home/user/src/drafts/a.md", True),
    ("**/drafts/**", "x/drafts.md", False),
    ("**/drafts/**", "mydrafts/a.md", False),
    ("**/*.before-review*", "c/ship.SKILL.before-review.md", True),
    ("*.md", "a/b.md", False),
    ("a/?.md", "a/b.md", True),
    ("a/?.md", "a/bc.md", False),
    ("a/[!x]*.md", "a/b.md", True),
    ("a/[!x]*.md", "a/x.md", False),
    ("a/[b]/c.md", "a/b/c.md", True),
    ("a.b/**", "aXb/c.md", False),
])
def test_glob_semantics(glob, path, hit):
    assert bool(glob_regex(glob).fullmatch(path)) is hit


@pytest.mark.parametrize("glob", ["drafts/", "./drafts/**", "  **/drafts/  ", "././drafts/"])
def test_folder_globs_are_normalised(tmp_path, make_cfg, store_for, glob):
    src = tmp_path / "src"
    note(src / "real.md")
    note(src / "drafts" / "d.md")
    s = store_for(make_cfg(f'[memory.projects.global]\nsources = ["{src}"]\nexclude = ["{glob}"]\n'))
    s.refresh(force=True)
    assert paths(s) == [str(src / "real.md")]


@pytest.mark.parametrize("glob", ["drafts//", "drafts/**/", "**/drafts/**/", ".//drafts/", "**//drafts//**",
                                  "{src}//drafts/", "{src}/drafts/**/"])
def test_double_slash_and_trailing_starstar_slash_globs(tmp_path, make_cfg, store_for, glob):
    src = tmp_path / "src"
    note(src / "real.md")
    note(src / "drafts" / "d.md")
    note(src / "drafts" / "deep" / "e.md")
    s = store_for(make_cfg(f'[memory.projects.global]\nsources = ["{src}"]\nexclude = ["{glob.format(src=src)}"]\n'))
    s.refresh(force=True)
    assert paths(s) == [str(src / "real.md")]


@pytest.mark.parametrize("body, says", [
    ('[memory]\nenabled = true\n[memory.projects.global]\nexclude = ["[z-a].md"]\n', "memory.projects.global.exclude"),
    ("this is = = not toml\n", "line 1"),
    ("[memory]\nenabled = true\nmin_free_gb = [1]\n", "min_free_gb"),
    ("[memory]\nenabled = true\n[memory.projects.x]\nmatch = 5\n", "match"),
    ("[memory]\nenabled = true\nprojects = 5\n", "memory.projects"),
    ("memory = 5\n", "table"),
])
def test_bad_settings_exit_2_with_a_message(capsys, body, says):
    settings_path().parent.mkdir(parents=True, exist_ok=True)
    settings_path().write_text(body, encoding="utf-8")
    assert cli.main(["memory", "check"]) == 2
    err = capsys.readouterr().err
    assert f"bad memory settings in {settings_path()}" in err and says in err


def test_bad_glob_names_project_and_glob(make_cfg):
    with pytest.raises(ValueError, match=r"memory\.projects\.global\.exclude: '\[z-a\]\.md': bad character range"):
        make_cfg('[memory.projects.global]\nexclude = ["[z-a].md"]\n')


@no_modes
def test_unreadable_settings_exit_2(capsys):
    p = settings_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("")
    p.chmod(0)
    try:
        assert cli.main(["memory", "check"]) == 2
    finally:
        p.chmod(0o600)
    assert f"bad memory settings in {p}" in capsys.readouterr().err


def test_relative_glob_never_drops_a_source_living_under_a_matching_folder(tmp_path, make_cfg, store_for):
    src = tmp_path / "wc" / "notes"
    kept = note(src / "n.md")
    dropped = note(src / "wc" / "copy.md")
    s = store_for(make_cfg(f'[memory.projects.global]\nsources = ["{src}"]\nexclude = ["**/wc/**"]\n'))
    s.refresh(force=True)
    assert paths(s) == [str(kept)] and str(dropped) not in paths(s)
    s.close()
    s = store_for(make_cfg(f'[memory.projects.global]\nsources = ["{src}"]\nexclude = ["{tmp_path}/wc/**"]\n'))
    s.refresh(force=True)
    assert paths(s) == []  # an absolute glob still can, on purpose


def test_exclude_must_be_a_list_of_globs(tmp_path, make_cfg):
    with pytest.raises(ValueError, match="memory.projects.global.exclude"):
        make_cfg('[memory.projects.global]\nexclude = "**/drafts/**"\n')
    with pytest.raises(ValueError, match="memory.projects.global.exclude"):
        make_cfg('[memory.projects.global]\nexclude = [""]\n')


@no_modes
def test_excluded_folder_is_never_listed(tmp_path, make_cfg, store_for):
    src = tmp_path / "src"
    note(src / "real.md")
    locked = note(src / "drafts" / "x.md").parent
    s = store_for(make_cfg(f'[memory.projects.global]\nsources = ["{src}"]\nexclude = ["drafts/**"]\n'))
    locked.chmod(0)
    try:
        r = s.refresh(force=True)
    finally:
        locked.chmod(0o755)
    assert r == {"added": 1, "changed": 0, "removed": 0, "warnings": 0}
    assert Exclude(["drafts/**"]).match_dir("drafts", locked)


def test_scheduled_refresh_indexes_a_new_note_for_readers(tmp_path, make_cfg, store_for):
    src = tmp_path / "src"
    note(src / "first.md")
    cfg = make_cfg(f'[memory.projects.global]\nsources = ["{src}"]\n')
    server = store_for(cfg)
    server.refresh(force=True)
    note(src / "second.md", "numbat")
    reader = store_for(cfg, take_lock=False)  # like the recall hook: index.db as it stands, no refresh of its own
    assert reader.search("numbat", [GLOBAL]) == []
    assert server.scheduled_refresh()["added"] == 1
    assert [h["title"] for h in reader.search("numbat", [GLOBAL])] == ["second"]


def test_background_refresh_respects_min_free_and_the_lock(tmp_path, make_cfg, store_for, monkeypatch):
    cfg = make_cfg()
    s = store_for(cfg)
    reader = store_for(cfg, take_lock=False)
    assert reader.scheduled_refresh() == {}
    monkeypatch.setattr(Store, "free_gb", staticmethod(lambda p: 0.5))
    cfg.min_free_gb = 1
    calls = []
    monkeypatch.setattr(s, "refresh", lambda *a, **k: calls.append(1) or {})
    assert "below min_free_gb (1" in s.scheduled_refresh()["skipped"] and calls == []


def test_failed_scheduled_refresh_is_a_warning_and_the_index_is_served(make_cfg, store_for, monkeypatch):
    s = store_for(make_cfg())
    s.write(GLOBAL, "Kept", "wombat", {})
    monkeypatch.setattr(s, "refresh", lambda *a, **k: (_ for _ in ()).throw(OSError("disk I/O error")))
    assert "disk I/O error" in s.scheduled_refresh()["error"]
    assert s.health()["index_warnings"] == ["refresh failed: OSError"]
    assert [h["title"] for h in s.search("wombat", [GLOBAL])] == ["Kept"]
