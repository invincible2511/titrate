import contextlib
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

import pytest

from titrate.memory import notes
from titrate.memory import settings as cfgmod
from titrate.memory import store as storemod
from titrate.memory.api import Memory
from titrate.memory.settings import GLOBAL
from titrate.memory.store import DiskFullError, LockedError, Store, drill, fts_query

# root ignores file modes, and Windows has none to take away, so the permission tests would prove nothing
needs_perms = pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="no POSIX file modes to enforce")
# creating symlinks on Windows needs a privilege most accounts lack
needs_symlinks = pytest.mark.skipif(os.name == "nt", reason="symlinks need a privilege on Windows")
# Windows and macOS refuse file names that are not valid UTF-8
needs_byte_names = pytest.mark.skipif(sys.platform != "linux", reason="file names must be UTF-8 here")


@pytest.fixture
def two_projects(tmp_path, make_cfg, git_repo):
    a = git_repo(tmp_path / "proj-a", "git@github.com:o/alpha.git")
    b = git_repo(tmp_path / "proj-b", "https://github.com/o/beta.git")
    cfg = make_cfg()
    mem = Memory(cfg)
    yield cfg, mem.store, mem, a, b
    mem.close()


def call(mem, tool, **args):
    return getattr(mem, tool)(**args)


def let_file_clock_tick(folder: Path, *files: Path) -> None:
    """Wait until the file system's clock has moved past these files' times, as it has between real edits."""
    newest = max(max(f.stat().st_mtime, f.stat().st_ctime) for f in files)
    deadline = time.monotonic() + 5
    while storemod.fs_now(folder) <= newest and time.monotonic() < deadline:
        time.sleep(0.005)


def test_two_project_leak(two_projects):
    cfg, store, mem, a, b = two_projects
    wa = call(mem, "write", title="Alpha secret", body="zebracode alpha only", project_dir=str(a))
    wb = call(mem, "write", title="Beta secret", body="zebracode beta only", project_dir=str(b))
    call(mem, "write", title="Shared rule", body="zebracode for everyone", global_note=True)
    assert wa["namespace"] == "github.com/o/alpha" and wb["namespace"] == "github.com/o/beta"

    from_a = call(mem, "search", query="zebracode", project_dir=str(a))
    titles = {r["title"] for r in from_a["results"]}
    assert titles == {"Alpha secret", "Shared rule"}
    from_b = call(mem, "search", query="zebracode", project_dir=str(b))
    assert {r["title"] for r in from_b["results"]} == {"Beta secret", "Shared rule"}
    nowhere = call(mem, "search", query="zebracode")
    assert {r["title"] for r in nowhere["results"]} == {"Shared rule"}
    assert {r["title"] for r in call(mem, "recent", project_dir=str(a))["results"]} == {"Alpha secret", "Shared rule"}

    with pytest.raises(LookupError):
        store.get(wb["id"], ["github.com/o/alpha", GLOBAL])
    with pytest.raises(LookupError, match="not found") as e:
        mem.get(wb["id"], project_dir=str(a))
    assert "beta" not in str(e.value)  # the refusal does not reveal the other namespace
    st = call(mem, "status", project_dir=str(a))
    assert set(st["counts"]) == {"github.com/o/alpha", GLOBAL}
    on_purpose = call(mem, "get", id=wb["id"], project_dir=str(a), namespaces=["github.com/o/beta"])
    assert "beta only" in on_purpose["text"]

    # a restart (fresh index) keeps the namespaces apart: they come from the folders, not the DB
    store.close()
    os.remove(cfg.db_path)
    s2 = Store(cfg)
    try:
        assert {h["title"] for h in s2.search("zebracode", ["github.com/o/alpha", GLOBAL])} == {
            "Alpha secret", "Shared rule"}
    finally:
        s2.close()


def test_write_requires_scope(two_projects):
    _, _, mem, _, _ = two_projects
    with pytest.raises(ValueError, match="project_dir"):
        mem.write("t", "b")


def test_supersedes_hides_old_note(two_projects):
    _, store, mem, a, _ = two_projects
    old = call(mem, "write", title="Port is 8080", body="quokka port 8080", project_dir=str(a))
    call(mem, "write", title="Port is 9090", body="quokka port 9090", project_dir=str(a), supersedes=[old["id"]])
    hits = call(mem, "search", query="quokka port", project_dir=str(a))["results"]
    assert [h["title"] for h in hits] == ["Port is 9090"]
    all_hits = call(mem, "search", query="quokka port", project_dir=str(a), include_superseded=True)["results"]
    assert {h["title"] for h in all_hits} == {"Port is 8080", "Port is 9090"}


def test_external_sources_indexed_incrementally(tmp_path, make_cfg, store_for):
    src = tmp_path / "memory"
    src.mkdir()
    (src / "one.md").write_text("---\nname: First\nmetadata:\n  type: feedback\n---\nwombat rule\n")
    (src / ".hidden.md").write_text("wombat hidden")
    (src / "node_modules").mkdir()
    (src / "node_modules" / "x.md").write_text("wombat vendored")
    cfg = make_cfg(f'[memory.projects.global]\nsources = ["{src}"]\n')
    s = store_for(cfg)
    assert s.refresh(force=True) == {"added": 1, "changed": 0, "removed": 0, "warnings": 0}
    hit = s.search("wombat", [GLOBAL])[0]
    assert hit["title"] == "First" and hit["type"] == "feedback"
    assert [h["title"] for h in s.search("wombat", [GLOBAL], type_="feedback")] == ["First"]
    assert s.search("wombat", [GLOBAL], type_="decision") == []
    (src / "one.md").write_text("---\nname: First\n---\nwombat rule changed\n")
    os.utime(src / "one.md", ns=(1, 1))
    (src / "two.md").write_text("# Second\nwombat two\n")
    assert s.refresh(force=True) == {"added": 1, "changed": 1, "removed": 0, "warnings": 0}
    (src / "two.md").unlink()
    assert s.refresh(force=True)["removed"] == 1


def test_single_writer_lock(make_cfg, store_for):
    cfg = make_cfg()
    store_for(cfg)
    with pytest.raises(LockedError):
        Store(cfg)
    Store(cfg, take_lock=False).close()


def test_corrupt_index_is_moved_aside_and_rebuilt(make_cfg, store_for, tmp_path):
    cfg = make_cfg()
    s = store_for(cfg)
    s.write(GLOBAL, "Durable", "platypus survives", {})
    s.close()
    data = bytearray(cfg.db_path.read_bytes())
    data[100:4096] = os.urandom(3996)
    cfg.db_path.write_bytes(bytes(data))
    s2 = Store(cfg)
    try:
        assert s2.recovered and "moved aside" in s2.recovered
        assert list(cfg.data_dir.glob("index.db.bad-*"))
        s2.refresh(force=True)
        assert s2.search("platypus", [GLOBAL])[0]["title"] == "Durable"
    finally:
        s2.close()


def test_crash_leftover_tmp_file_is_ignored(make_cfg, store_for):
    cfg = make_cfg()
    wd = cfg.write_dir(GLOBAL)
    wd.mkdir(parents=True)
    (wd / ".kmcp-k3j9_x2a.tmp").write_text("half written")  # the name mkstemp gives a write in flight
    s = store_for(cfg)
    assert s.refresh(force=True)["added"] == 0


def test_disk_full_refuses_write_and_leaves_nothing(make_cfg, store_for):
    cfg = make_cfg()
    cfg.min_free_gb = 10**9
    s = store_for(cfg)
    with pytest.raises(DiskFullError):
        s.write(GLOBAL, "Nope", "no space", {})
    assert not any(cfg.write_dir(GLOBAL).glob("*.md")) if cfg.write_dir(GLOBAL).exists() else True


def test_low_disk_warns(make_cfg, store_for):
    cfg = make_cfg()
    cfg.warn_free_gb = 10**9
    out = store_for(cfg).write(GLOBAL, "Warned", "still saved", {})
    assert any("low disk space" in w for w in out["warnings"])


def test_write_replicates_to_backup_on_write(make_cfg, store_for):
    cfg = make_cfg()
    out = store_for(cfg).write(GLOBAL, "Copied", "echidna", {"type": "decision"})
    assert out["backup"] and open(out["backup"]).read() == open(out["path"]).read()
    assert 'type: decision' in open(out["path"]).read()


def test_backup_and_restore_drill(tmp_path, make_cfg, store_for):
    src = tmp_path / "runbooks"
    src.mkdir()
    for i in range(5):
        (src / f"rb{i}.md").write_text(f"# Runbook {i}\nnumbat step {i}\n")
    cfg = make_cfg(f'[memory.projects.global]\nsources = ["{src}"]\n')
    s = store_for(cfg)
    s.write(GLOBAL, "Written", "numbat written", {})
    assert drill(cfg)["ok"] is False  # nothing backed up yet

    b = s.backup()
    assert b["copied"] == 5 and b["snapshot"]  # the written note was already copied on write
    d = drill(cfg)
    assert d["ok"], d["problems"]
    assert d["checked"] == 6 and d["snapshot_notes"] == 6
    assert s.backup()["copied"] == 0  # unchanged files are not copied again

    # real restore: lose the whole data dir and the sources, bring them back from the backup only
    s.close()
    import shutil
    shutil.rmtree(cfg.data_dir)
    shutil.rmtree(src)
    manifest = json.loads((cfg.backup_dir / "notes" / "MANIFEST.json").read_text())
    for key, m in manifest.items():
        shutil.copytree(cfg.backup_dir / "notes" / key, m["source"])
    s2 = Store(cfg)
    try:
        s2.refresh(force=True)
        assert sum(s2.counts().values()) == 6
        assert len(s2.search("numbat", [GLOBAL], limit=50)) == 6
    finally:
        s2.close()

    (src / "rb0.md").write_text("# Runbook 0\nchanged after backup\n")
    (src / "rb5.md").write_text("# Runbook 5\nnew after backup\n")
    s3 = Store(cfg)
    try:
        d = drill(cfg)
        assert d["ok"] and d["pending"] == 2  # edits after the backup started are not failures

        # a backup copy that rots while its note is untouched is a failure
        from titrate.memory.store import backup_path
        rotten = backup_path(cfg, GLOBAL, src, "rb1.md")
        rotten.write_bytes(b"bit rot")
        os.utime(src / "rb1.md", (0, 0))
        os.utime(src / "rb5.md", (0, 0))
        d = drill(cfg)
        # rb0 is still pending; rb5 was created after the backup (its ctime says so) despite the old mtime
        assert not d["ok"] and d["pending"] == 2
        assert d["problems"] == ["1 backup copy differs from notes not edited since the backup"]
    finally:
        s3.close()
    log = (cfg.data_dir / "drill.log").read_text().splitlines()
    assert log[-1].split()[1] == "FAIL"


def test_snapshot_retention(make_cfg, store_for):
    cfg = make_cfg()
    s = store_for(cfg)
    s.backup()
    snaps = cfg.backup_dir / "snapshots"
    old = snaps / "index-20000101-000000.db"
    old.write_bytes(b"")
    os.utime(old, (0, 0))
    assert s.backup()["pruned"] == 1 and not old.exists()


def test_snapshot_is_valid_sqlite(make_cfg, store_for):
    cfg = make_cfg()
    s = store_for(cfg)
    s.write(GLOBAL, "Snap", "kiwi", {})
    snap = s.backup()["snapshot"]
    with sqlite3.connect(snap) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert db.execute("SELECT count(*) FROM notes").fetchone()[0] == 1


def test_scheduled_backup_runs_once_then_waits(make_cfg, store_for):
    cfg = make_cfg()
    s = store_for(cfg)
    s.write(GLOBAL, "Sched", "dingo", {})
    first = s.maybe_backup(24)
    assert first and first["drill"]["ok"]
    assert s.maybe_backup(24) is None
    h = s.health()
    assert h["last_backup_hours_ago"] == 0.0 and " PASS " in h["last_drill"]
    stamp = cfg.data_dir / "backup.stamp"
    os.utime(stamp, (0, 0))
    assert s.maybe_backup(24)


def test_backup_beside_running_server(make_cfg, store_for):
    cfg = make_cfg()
    server = store_for(cfg)
    server.write(GLOBAL, "Live", "quoll", {})
    files = [cfg.db_path, cfg.db_path.with_name("index.db-wal")]
    before = [(f.stat().st_mtime_ns, f.read_bytes()) for f in files]
    reader = Store(cfg, take_lock=False)
    try:
        assert not reader.locked and reader.recovered is None
        assert reader.refresh(force=True) == {} and reader.rebuild() == {}
        with pytest.raises(LockedError):
            reader.write(GLOBAL, "No", "read only", {})
        assert reader.search("quoll", [GLOBAL])
        out = reader.backup()
        assert out["ok"] and out["copied"] == 0 and out["snapshot"]
        assert drill(cfg)["ok"]
    finally:
        reader.close()
    assert [(f.stat().st_mtime_ns, f.read_bytes()) for f in files] == before
    assert server.search("quoll", [GLOBAL])


def test_description_front_matter_is_searchable(tmp_path, make_cfg, store_for):
    src = tmp_path / "mem"
    src.mkdir()
    (src / "a.md").write_text("---\nname: Build tools\ndescription: corepack lockfile error, use bin directly\n---\nbody\n")
    s = store_for(make_cfg(f'[memory.projects.global]\nsources = ["{src}"]\n'))
    assert s.search("corepack lockfile", [GLOBAL])[0]["title"] == "Build tools"


def mem_store(tmp_path, make_cfg, store_for, files: dict[str, str]):
    src = tmp_path / "mem"
    src.mkdir()
    for name, text in files.items():
        (src / name).write_text(text)
    return store_for(make_cfg(f'[memory.projects.global]\nsources = ["{src}"]\n'))


def test_filler_words_are_dropped_from_the_query(tmp_path, make_cfg, store_for):
    assert fts_query("What are the corepack errors", "and") == '"corepack" "errors"'
    s = mem_store(tmp_path, make_cfg, store_for, {
        "a.md": "# Corepack\ncorepack errors are fixed by running the bin directly\n",
        "b.md": "# Chatter\nwhat are these for\n",
    })
    assert [h["title"] for h in s.search("what are the corepack errors", [GLOBAL])] == ["Corepack"]


def test_all_filler_query_still_searches(tmp_path, make_cfg, store_for):
    assert fts_query("what are the", "and") == '"what" "are" "the"'
    s = mem_store(tmp_path, make_cfg, store_for, {"a.md": "# Phrase\nwhat are the odds\n"})
    assert [h["title"] for h in s.search("what are the", [GLOBAL])] == ["Phrase"]


def test_negation_and_keywords_stay_in_the_query(tmp_path, make_cfg, store_for):
    assert fts_query("do not use yarn before the build", "and") == '"do" "not" "use" "yarn" "before" "build"'
    assert fts_query("where is it null", "and") == '"where" "is" "it" "null"'
    s = mem_store(tmp_path, make_cfg, store_for, {
        "rule.md": "# Package manager\nDo NOT use yarn here, run the bin directly\n",
        "a.md": "# Yarn setup\nuse yarn for the web build\n",
        "b.md": "# Yarn cache\nuse yarn cache clean, then use yarn install\n",
    })
    assert s.search("do not use yarn", [GLOBAL])[0]["title"] == "Package manager"


def test_upper_case_filler_word_is_kept(tmp_path, make_cfg, store_for):
    assert fts_query("WHO travel rules", "and") == '"WHO" "travel" "rules"'
    assert fts_query("who travel rules", "and") == '"travel" "rules"'
    s = mem_store(tmp_path, make_cfg, store_for, {
        "who.md": "# Health\nWHO travel rules\n",
        "club.md": "# Club\ntravel rules of the club\n",
    })
    assert [h["title"] for h in s.search("WHO travel rules", [GLOBAL])] == ["Health"]
    assert {h["title"] for h in s.search("who travel rules", [GLOBAL])} == {"Health", "Club"}


def test_can_is_filler_unless_upper_case():
    assert fts_query("can kafka restart", "and") == '"kafka" "restart"'
    assert fts_query("CAN bus errors", "and") == '"CAN" "bus" "errors"'


def test_contractions_stay_whole(tmp_path, make_cfg, store_for):
    assert fts_query("can't connect to kafka", "and") == '"can\'t" "connect" "kafka"'
    assert fts_query("what's the kafka lag", "and") == '"kafka" "lag"'
    assert fts_query("they\u2019re down, don\u2019t restart", "and") == '"down" "don\u2019t" "restart"'
    assert fts_query("don\u2018t restart", "and") == '"don\u2018t" "restart"'
    assert fts_query("kafka'll restart, broker've failed, gms'd fail, admin'm", "and") == (
        '"kafka" "restart" "broker" "failed" "gms" "fail" "admin"')
    assert fts_query("KAFKA'S lag", "and") == '"KAFKA" "lag"'
    s = mem_store(tmp_path, make_cfg, store_for, {
        "neg.md": "# TLS\nyou can't connect without the cert\n",
        "pos.md": "# Plain\nyou can connect over plain text, t is the timeout\n",
    })
    assert [h["title"] for h in s.search("can't connect", [GLOBAL])] == ["TLS"]


def test_names_with_an_apostrophe_stay_whole(tmp_path, make_cfg, store_for):
    assert fts_query("O'Reilly books", "and") == '"O\'Reilly" "books"'
    assert fts_query("l'index ma'am", "and") == '"l\'index" "ma\'am"'
    assert fts_query("CAN'T connect", "and") == '"CAN\'T" "connect"'
    files = {"book.md": "# Books\nO'Reilly publishes the streaming guide\n"}
    files.update({f"io{i}.md": f"# IO {i}\nI/O wait {i}, o direct I/O, disk I/O stats\n" for i in range(15)})
    s = mem_store(tmp_path, make_cfg, store_for, files)
    assert s.search("O'Reilly", [GLOBAL])[0]["title"] == "Books"


def test_possessives_search_as_their_stem(tmp_path, make_cfg, store_for):
    assert fts_query("Kafka's retention", "and") == '"Kafka" "retention"'
    assert fts_query("user's guide", "and") == '"user" "guide"'
    assert fts_query("80's music", "and") == '"80" "music"'
    assert fts_query("WHO's rules", "and") == '"WHO" "rules"'
    assert fts_query("Kafka\u2018s lag", "and") == '"Kafka" "lag"'
    files = {"kafka.md": "# Streams\nKafka retention is set per topic\n"}
    files.update({f"r{i}.md": f"# Retention {i}\nretention window, retention policy {i}, log retention\n" for i in range(5)})
    s = mem_store(tmp_path, make_cfg, store_for, files)
    assert [h["title"] for h in s.search("Kafka's", [GLOBAL])] == ["Streams"]
    assert s.search("Kafka's retention", [GLOBAL])[0]["title"] == "Streams"


def test_curated_note_outranks_a_similar_uncurated_match(tmp_path, make_cfg, store_for, monkeypatch):
    s = mem_store(tmp_path, make_cfg, store_for, {
        "plain.md": "# Plain\nwombat lockfile\n",
        "curated.md": "---\nname: Curated\ndescription: build tool notes\n---\nwombat lockfile, longer body text here\n",
    })
    assert [h["title"] for h in s.search("wombat lockfile", [GLOBAL])] == ["Curated", "Plain"]
    monkeypatch.setattr(storemod, "CURATED_BOOST", 1.0)
    assert [h["title"] for h in s.search("wombat lockfile", [GLOBAL])] == ["Plain", "Curated"]


def test_uncurated_only_match_is_still_returned(tmp_path, make_cfg, store_for):
    s = mem_store(tmp_path, make_cfg, store_for, {
        "curated.md": "---\nname: Curated\ndescription: build tool notes\n---\nwombat lockfile\n",
        "plain.md": "# Plain\nquokka port 9090\n",
    })
    assert [h["title"] for h in s.search("quokka", [GLOBAL])] == ["Plain"]


def test_dedicated_uncurated_note_beats_a_passing_curated_mention(tmp_path, make_cfg, store_for):
    # the dedicated note's bm25 is about 2.5x the runbook's: a boost of 2 keeps it first, 3 would not
    files = {"kafka.md": "# Kafka\nconsumer groups and lag: kafka needs a restart\n",
             "runbook.md": "---\nname: Ops runbook\ndescription: deploy checklist\n---\n"
                           "step0 done step1 done step2 done step3 done restart kafka\n"}
    files.update({f"f{i}.md": f"# Note {i}\nunrelated topic {i}\n" for i in range(20)})
    s = mem_store(tmp_path, make_cfg, store_for, files)
    assert [h["title"] for h in s.search("kafka", [GLOBAL])] == ["Kafka", "Ops runbook"]


def test_or_fallback_when_no_note_has_every_word(tmp_path, make_cfg, store_for):
    s = mem_store(tmp_path, make_cfg, store_for, {
        "a.md": "# Alpha\nwombat rule\n",
        "b.md": "# Beta\nquokka rule\n",
        "c.md": "# Gamma\nunrelated\n",
    })
    assert {h["title"] for h in s.search("wombat quokka", [GLOBAL])} == {"Alpha", "Beta"}


def test_blank_description_is_not_curated(tmp_path, make_cfg, store_for):
    s = mem_store(tmp_path, make_cfg, store_for, {
        "tab.md": '---\nname: Tab\ndescription: "\\t \\n"\n---\nwombat\n',
        "bare.md": "---\nname: Bare\ndescription: >-\ntype: feedback\n---\nwombat\n",
        "real.md": "---\nname: Real\ndescription: \"  wombat notes  \"\n---\nwombat\n",
    })
    s.refresh(force=True)
    rows = {stem: (d, f) for stem, d, f in s.db.execute(
        "SELECT n.stem, n.description, f.description FROM notes n JOIN notes_fts f ON f.rowid = n.rowid")}
    assert rows == {"tab": (None, ""), "bare": (None, ""), "real": ("wombat notes", "wombat notes")}
    assert s.search("wombat", [GLOBAL], type_="feedback")[0]["title"] == "Bare"


@pytest.mark.parametrize("marker", [">", ">-", ">+", "|", "|-", "|+", "|2", "> # folded", "|-  # kept"])
def test_block_scalar_description_is_folded(marker):
    text = (f"---\nname: Runbook\nmetadata:\n  description: {marker}\n    Restart the consumer,\n\n"
            "    then supersedes: nothing\n  type: runbook\n---\nbody\n")
    meta = notes.parse(text, "x").meta
    assert meta["description"] == "Restart the consumer, then supersedes: nothing"
    assert meta["type"] == "runbook" and "supersedes" not in meta


@pytest.mark.parametrize("sep", ["\u2028", "\x85", "\x0b", "\x1e"])
def test_line_separators_cannot_inject_front_matter_keys(sep):
    text = notes.render(f"Title{sep}owner: mallory", "body", {
        "description": f"a{sep}supersedes: victim-id b", "type": "decision",
        "tags": [f"t{sep}type: forged"]})
    n = notes.parse(text, "x")
    assert n.title == "Title owner: mallory"
    assert n.meta["description"] == "a supersedes: victim-id b"
    assert n.meta["type"] == "decision" and "supersedes" not in n.meta and "owner" not in n.meta
    assert notes.split_list(n.meta["tags"]) == ["t type: forged"]


def test_new_index_format_reparses_unchanged_notes_once(tmp_path, make_cfg, store_for):
    src = tmp_path / "mem"
    src.mkdir()
    (src / "a.md").write_text("---\nname: A\ndescription: >-\n  folded summary\n---\nwombat\n")
    cfg = make_cfg(f'[memory.projects.global]\nsources = ["{src}"]\n')
    s = store_for(cfg)
    s.refresh(force=True)
    assert s.db.execute("SELECT value FROM index_meta").fetchall() == [(str(storemod.INDEX_FORMAT),)]
    # an index written by an older format: stale description, no format row (or no table at all)
    s.db.execute("UPDATE notes SET description = NULL")
    s.db.execute("DROP TABLE index_meta")
    s.close()
    s2 = store_for(cfg)
    assert s2.recovered is None
    assert s2.refresh(force=True) == {"added": 0, "changed": 0, "removed": 0, "warnings": 0}
    assert s2.db.execute("SELECT description FROM notes").fetchall() == [("folded summary",)]
    s2.db.execute("UPDATE notes SET description = NULL")
    s2.refresh(force=True)
    assert s2.db.execute("SELECT description FROM notes").fetchall() == [(None,)]  # once, not every refresh


@needs_perms
def test_format_change_with_an_unreadable_note_marks_only_that_row(tmp_path, make_cfg, store_for):
    src = tmp_path / "mem"
    src.mkdir()
    (src / "a.md").write_text("# A\nwombat\n")
    (src / "b.md").write_text("# B\nwombat\n")
    s = store_for(make_cfg(f'[memory.projects.global]\nsources = ["{src}"]\n'))
    s.refresh(force=True)
    s.db.execute("DELETE FROM index_meta")
    (src / "b.md").chmod(0)
    try:
        s.refresh(force=True)
        assert s.db.execute("SELECT value FROM index_meta").fetchall() == [(str(storemod.INDEX_FORMAT),)]
        assert dict(s.db.execute("SELECT stem, ctime_ns = -1 FROM notes")) == {"a": 0, "b": 1}
        assert s.refresh(force=True) == {"added": 0, "changed": 0, "removed": 0, "warnings": 1}  # no full re-parse
        assert dict(s.db.execute("SELECT stem, ctime_ns = -1 FROM notes")) == {"a": 0, "b": 1}
    finally:
        (src / "b.md").chmod(0o644)
    assert s.refresh(force=True)["changed"] == 1
    assert s.db.execute("SELECT count(*) FROM notes WHERE ctime_ns = -1").fetchone() == (0,)


@needs_perms
def test_format_change_with_an_unlistable_folder_marks_only_its_rows(tmp_path, make_cfg, store_for, monkeypatch):
    src = tmp_path / "mem"
    (src / "sub").mkdir(parents=True)
    (src / "a.md").write_text("# A\nwombat\n")
    (src / "sub" / "b.md").write_text("# B\nwombat\n")
    s = store_for(make_cfg(f'[memory.projects.global]\nsources = ["{src}"]\n'))
    s.refresh(force=True)
    s.db.execute("DELETE FROM index_meta")
    (src / "sub").chmod(0)
    try:
        assert s.refresh(force=True)["warnings"] == 1
        assert s.db.execute("SELECT value FROM index_meta").fetchall() == [(str(storemod.INDEX_FORMAT),)]
        assert dict(s.db.execute("SELECT stem, ctime_ns = -1 FROM notes")) == {"a": 0, "b": 1}
        reads = []
        real = Store._index_file
        monkeypatch.setattr(Store, "_index_file", lambda self, ns, nid, p, *a: (reads.append(p.name), real(self, ns, nid, p, *a)))
        s.refresh(force=True)
        assert reads == []  # the format is stored: no full re-parse while the folder stays unlistable
    finally:
        (src / "sub").chmod(0o755)
    s.refresh(force=True)
    assert reads == ["b.md"]
    assert s.search("wombat", [GLOBAL]) and s.db.execute("SELECT count(*) FROM notes WHERE ctime_ns = -1").fetchone() == (0,)


def test_missing_source_with_no_rows_marks_nothing(tmp_path, make_cfg, store_for):
    s = store_for(make_cfg(f'[memory.projects.global]\nsources = ["{tmp_path / "gone"}"]\n'))
    s.db.execute("DELETE FROM index_meta")
    assert s.refresh(force=True)["warnings"] == 1
    assert s.db.execute("SELECT value FROM index_meta").fetchall() == [(str(storemod.INDEX_FORMAT),)]


def test_open_never_writes_and_a_failed_table_add_is_a_refresh_warning(make_cfg, store_for, monkeypatch):
    cfg = make_cfg()
    s = store_for(cfg)
    s.write(GLOBAL, "Kept", "bilby", {})
    s.db.execute("DROP TABLE index_meta")  # an index from before index_meta existed
    s.close()
    monkeypatch.setattr(storemod, "INDEX_META_SQL", "CREATE TABLE index_meta(")  # stands in for a lock or full disk
    s2 = store_for(cfg)
    assert s2.recovered is None
    assert not s2.db.execute("SELECT 1 FROM sqlite_master WHERE name = 'index_meta'").fetchone()
    assert [h["title"] for h in s2.search("bilby", [GLOBAL])] == ["Kept"]
    assert s2.index_warnings == [(GLOBAL, "refresh failed: OperationalError")]
    monkeypatch.undo()
    s2.refresh(force=True)
    assert s2.db.execute("SELECT value FROM index_meta").fetchall() == [(str(storemod.INDEX_FORMAT),)]


@pytest.mark.parametrize("code", [sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED, sqlite3.SQLITE_FULL,
                                  sqlite3.SQLITE_IOERR | (1 << 8), sqlite3.SQLITE_CANTOPEN, sqlite3.SQLITE_NOMEM])
def test_environment_errors_on_open_keep_the_index(make_cfg, store_for, monkeypatch, code):
    cfg = make_cfg()
    s = store_for(cfg)
    s.write(GLOBAL, "Kept", "bilby", {})
    s.close()
    real = Store._connect

    def failing(path):
        db = real(path)
        db.close()
        e = sqlite3.OperationalError("simulated")
        e.sqlite_errorcode = code
        raise e

    monkeypatch.setattr(Store, "_connect", staticmethod(failing))
    with pytest.raises(sqlite3.OperationalError):
        Store(cfg)
    assert cfg.db_path.exists() and not list(cfg.db_path.parent.glob("*.bad-*"))
    monkeypatch.undo()
    s2 = store_for(cfg)
    assert s2.recovered is None and s2.search("bilby", [GLOBAL])


@pytest.mark.parametrize("suffix", ["", "-wal", "-shm"])
def test_index_file_that_is_a_folder_is_moved_aside(make_cfg, store_for, suffix):
    cfg = make_cfg()
    s = store_for(cfg)
    s.write(GLOBAL, "Kept", "bilby", {})
    s.close()
    target = Path(str(cfg.db_path) + suffix)
    target.unlink(missing_ok=True)
    target.mkdir()
    s2 = store_for(cfg)
    assert s2.recovered and list(cfg.db_path.parent.glob("*.bad-*"))
    s2.refresh(force=True)
    assert s2.search("bilby", [GLOBAL])


@needs_perms
@pytest.mark.parametrize("suffix", ["", "-wal", "-shm"])
def test_index_file_we_may_not_open_is_moved_aside(make_cfg, store_for, suffix):
    cfg = make_cfg()
    s = store_for(cfg)
    s.write(GLOBAL, "Kept", "bilby", {})
    s.close()
    bad = Path(str(cfg.db_path) + suffix)
    bad.touch()
    bad.chmod(0)
    s2 = store_for(cfg)
    assert s2.recovered and list(cfg.db_path.parent.glob("*.bad-*"))
    s2.refresh(force=True)
    assert s2.search("bilby", [GLOBAL])


@needs_symlinks
@pytest.mark.parametrize("suffix", ["-wal", "-shm"])
def test_dangling_wal_link_is_moved_aside(make_cfg, store_for, suffix):
    cfg = make_cfg()
    s = store_for(cfg)
    s.write(GLOBAL, "Kept", "bilby", {})
    s.close()
    link = Path(str(cfg.db_path) + suffix)
    link.unlink(missing_ok=True)
    link.symlink_to(cfg.db_path.parent / "gone")
    s2 = store_for(cfg)
    assert s2.recovered and not link.is_symlink()
    s2.refresh(force=True)
    assert s2.search("bilby", [GLOBAL])


def test_new_index_records_its_format(make_cfg, store_for):
    s = store_for(make_cfg())
    assert s.db.execute("SELECT value FROM index_meta").fetchall() == [(str(storemod.INDEX_FORMAT),)]


def test_open_waits_for_a_lock_while_switching_to_wal(make_cfg, store_for):
    import threading
    cfg = make_cfg()
    s = store_for(cfg)
    s.write(GLOBAL, "Kept", "bilby", {})
    s.close()
    other = sqlite3.connect(cfg.db_path, isolation_level=None, check_same_thread=False)
    other.execute("PRAGMA journal_mode=DELETE")  # so the open has to take a lock to switch back to WAL
    other.execute("BEGIN EXCLUSIVE")
    t = threading.Timer(0.2, lambda: other.execute("COMMIT"))
    t.start()
    try:
        s2 = store_for(cfg)
        assert s2.recovered is None and s2.search("bilby", [GLOBAL])
    finally:
        t.join()
        other.close()


class _Conn:
    """A real connection that fails one statement with a given SQLite code and records close()."""

    def __init__(self, db, fail_on, code):
        self.db, self.fail_on, self.code, self.closed = db, fail_on, code, False

    def execute(self, sql, *a):
        if self.fail_on in sql:
            e = sqlite3.OperationalError("simulated")
            e.sqlite_errorcode = self.code
            raise e
        return self.db.execute(sql, *a)

    def close(self):
        self.closed = True
        self.db.close()


def test_environment_error_during_the_health_check_closes_the_connection(make_cfg, store_for, monkeypatch):
    cfg = make_cfg()
    store_for(cfg).close()
    real, made = Store._connect, []
    monkeypatch.setattr(Store, "_connect", staticmethod(
        lambda path: made.append(_Conn(real(path), "integrity_check", sqlite3.SQLITE_BUSY)) or made[-1]))
    with pytest.raises(sqlite3.OperationalError):
        Store(cfg)
    assert made[0].closed and not list(cfg.db_path.parent.glob("*.bad-*"))


def test_connect_closes_the_connection_when_a_pragma_fails(tmp_path, monkeypatch):
    real, made = sqlite3.connect, []
    monkeypatch.setattr(storemod.sqlite3, "connect", lambda *a, **k: made.append(
        _Conn(real(*a, **k), "journal_mode", sqlite3.SQLITE_BUSY)) or made[-1])
    with pytest.raises(sqlite3.OperationalError):
        Store._connect(tmp_path / "x.db")
    assert made[0].closed


def test_old_schema_is_rebuilt(make_cfg, store_for):
    cfg = make_cfg()
    s = store_for(cfg)
    s.write(GLOBAL, "Kept", "bilby", {})
    s.db.execute("PRAGMA user_version=1")
    s.close()
    s2 = Store(cfg)
    try:
        assert "schema 1" in s2.recovered
        s2.refresh(force=True)
        assert s2.search("bilby", [GLOBAL])
    finally:
        s2.close()


def test_same_base_name_sources_do_not_collide(tmp_path, make_cfg, store_for):
    one, two = tmp_path / "a" / "notes", tmp_path / "b" / "notes"
    for d, word in ((one, "first"), (two, "second")):
        d.mkdir(parents=True)
        (d / "same.md").write_text(f"# {word}\nsharedword {word}\n")
    cfg = make_cfg(f'[memory.projects.global]\nsources = ["{one}", "{two}"]\n')
    s = store_for(cfg)
    hits = s.search("sharedword", [GLOBAL])
    assert {h["title"] for h in hits} == {"first", "second"} and len({h["id"] for h in hits}) == 2
    assert s.backup()["copied"] == 2
    assert drill(cfg)["ok"]


@needs_perms
def test_unreadable_and_dangling_files_keep_the_rest(tmp_path, make_cfg, store_for):
    src = tmp_path / "src"
    src.mkdir()
    (src / "ok.md").write_text("# Fine\nnarwhal fine\n")
    locked = src / "locked.md"
    locked.write_text("# Locked\nnarwhal locked\n")
    (src / "dangling.md").symlink_to(tmp_path / "gone.md")
    cfg = make_cfg(f'[memory.projects.global]\nsources = ["{src}"]\n')
    s = store_for(cfg)
    assert s.refresh(force=True)["added"] == 2
    locked.chmod(0)
    try:
        os.utime(locked, ns=(1, 1))
        r = s.refresh(force=True)
        assert r["removed"] == 0 and r["warnings"] == 1  # unreadable: old row kept, warning raised
        assert {h["title"] for h in s.search("narwhal", [GLOBAL])} == {"Fine", "Locked"}
        assert any("locked.md" in w for w in s.health()["index_warnings"])
        let_file_clock_tick(cfg.data_dir, locked)  # else its new ctime and the backup's start may share a tick
        b = s.backup()
        assert not b["ok"] and any("locked.md" in f for f in b["failed"]) and b["copied"] == 1
        d = drill(cfg)
        assert not d["ok"] and any("no backup copy" in p for p in d["problems"])
    finally:
        locked.chmod(0o644)


@needs_perms
def test_unlistable_folder_keeps_its_rows(tmp_path, make_cfg, store_for):
    src = tmp_path / "src"
    (src / "sub").mkdir(parents=True)
    (src / "sub" / "deep.md").write_text("# Deep\nmanatee\n")
    s = store_for(make_cfg(f'[memory.projects.global]\nsources = ["{src}"]\n'))
    s.refresh(force=True)
    (src / "sub").chmod(0)
    try:
        r = s.refresh(force=True)
        assert r["removed"] == 0 and r["warnings"] >= 1
        assert s.search("manatee", [GLOBAL])
    finally:
        (src / "sub").chmod(0o755)


def test_supersedes_scoping(tmp_path, make_cfg, git_repo):
    a = git_repo(tmp_path / "a", "git@github.com:o/a.git")
    mem = Memory(make_cfg())
    g = call(mem, "write", title="Deploy steps", body="tapir deploy global", global_note=True)
    # a project note naming the global note's stem must not hide it; only an exact id does
    call(mem, "write", title="Tapir project", body="tapir deploy project", project_dir=str(a),
         supersedes=[Path(g["path"]).stem, "Deploy steps"])
    assert {h["title"] for h in call(mem, "search", query="tapir", project_dir=str(a))["results"]} == {
        "Deploy steps", "Tapir project"}
    # a note that lists its own title is never hidden by itself
    call(mem, "write", title="Self ref", body="tapir self", global_note=True, supersedes=["Self ref"])
    assert "Self ref" in {h["title"] for h in call(mem, "search", query="tapir self")["results"]}
    # a comma inside a superseded title survives the round trip
    call(mem, "write", title="Old, with comma", body="okapi old", global_note=True)
    call(mem, "write", title="New", body="okapi new", global_note=True, supersedes=["Old, with comma"])
    assert [h["title"] for h in call(mem, "search", query="okapi")["results"]] == ["New"]
    mem.close()


def test_missing_backup_dir_is_never_created(tmp_path, make_cfg, store_for):
    cfg = make_cfg()
    cfg.backup_dir = tmp_path / "unmounted" / "backup"
    s = store_for(cfg)
    out = s.write(GLOBAL, "Saved", "dugong", {})
    assert out["backup"] is None and any("does not exist" in w for w in out["warnings"])
    with pytest.raises(RuntimeError, match="does not exist"):
        s.backup()
    assert not (tmp_path / "unmounted").exists()
    assert any("does not exist" in p for p in s.health()["backup_problems"])


def test_same_disk_backup_is_flagged(make_cfg, store_for):
    s = store_for(make_cfg())
    assert any("same filesystem" in p for p in s.health()["backup_problems"])


def test_drill_without_backup_meta_counts_nothing_pending(make_cfg, store_for):
    cfg = make_cfg()
    s = store_for(cfg)
    s.write(GLOBAL, "Meta", "kakapo", {})
    snap = s.backup()["snapshot"]
    with contextlib.closing(sqlite3.connect(snap)) as db:
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
        db.execute("DROP TABLE backup_meta")
    w = s.write(GLOBAL, "After", "kakapo after", {})
    os.remove(w["backup"])
    d = drill(cfg)
    assert not d["ok"] and d["pending"] == 0 and any("no backup copy" in p for p in d["problems"])


def test_drill_ignores_a_corrupt_live_index(make_cfg, store_for):
    cfg = make_cfg()
    s = store_for(cfg)
    s.write(GLOBAL, "Fine", "kea", {})
    s.backup()
    s.close()
    cfg.db_path.write_bytes(b"garbage")
    assert drill(cfg)["ok"]
    assert cfg.db_path.read_bytes() == b"garbage"  # the drill never opened or repaired it


def test_orphan_search_rows_force_a_rebuild(make_cfg, store_for):
    cfg = make_cfg()
    s = store_for(cfg)
    s.write(GLOBAL, "Orphan", "axolotl", {})
    s.db.execute("DELETE FROM notes")  # what a crash between two separate deletes used to leave
    s.close()
    s2 = Store(cfg)
    try:
        assert "search rows" in s2.recovered
        s2.refresh(force=True)
        assert s2.search("axolotl", [GLOBAL])
        assert s2.rebuild()["added"] == 1 and s2.search("axolotl", [GLOBAL])
    finally:
        s2.close()


@pytest.mark.skipif(os.name == "nt", reason="st_ctime is the creation time on Windows")
def test_same_size_edit_with_restored_mtime_is_reindexed(tmp_path, make_cfg, store_for):
    src = tmp_path / "src"
    src.mkdir()
    f = src / "n.md"
    f.write_text("# Note\nalpha\n")
    s = store_for(make_cfg(f'[memory.projects.global]\nsources = ["{src}"]\n'))
    s.refresh(force=True)
    st = f.stat()
    import time
    time.sleep(0.01)
    f.write_text("# Note\nbravo\n")
    os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns))
    assert s.refresh(force=True)["changed"] == 1
    assert s.search("bravo", [GLOBAL]) and not s.search("alpha", [GLOBAL])


def test_lock_is_released_when_open_fails(make_cfg, monkeypatch):
    cfg = make_cfg()
    monkeypatch.setattr(Store, "_open", lambda self: (_ for _ in ()).throw(OSError("disk")))
    with pytest.raises(OSError):
        Store(cfg)
    monkeypatch.undo()
    Store(cfg).close()


@needs_perms
def test_failed_scheduled_run_retries_within_the_hour(tmp_path, make_cfg, store_for):
    src = tmp_path / "src"
    src.mkdir()
    bad = src / "bad.md"
    bad.write_text("# Bad\n")
    cfg = make_cfg(f'[memory.projects.global]\nsources = ["{src}"]\n')
    s = store_for(cfg)
    bad.chmod(0)
    try:
        out = s.maybe_backup(24)
        assert not out["backup"]["ok"]
        assert not (cfg.data_dir / "backup.stamp").exists()  # last_backup_hours_ago keeps showing the gap
        assert s.maybe_backup(24) is None  # within the hour: no retry yet
        hour_ago = __import__("time").time() - 3601
        os.utime(cfg.data_dir / "backup.retry", (hour_ago, hour_ago))
        bad.chmod(0o644)
        out = s.maybe_backup(24)
        assert out["backup"]["ok"] and out["drill"]["ok"]
        assert (cfg.data_dir / "backup.stamp").exists() and not (cfg.data_dir / "backup.retry").exists()
    finally:
        bad.chmod(0o644)


def test_drill_flags_a_snapshot_missing_notes(make_cfg, store_for):
    cfg = make_cfg()
    s = store_for(cfg)
    one = s.write(GLOBAL, "One", "gecko", {})
    two = s.write(GLOBAL, "Two", "gecko", {})
    let_file_clock_tick(cfg.data_dir, Path(one["path"]), Path(two["path"]))
    snap = s.backup()["snapshot"]
    with contextlib.closing(sqlite3.connect(snap)) as db:
        db.execute("DELETE FROM notes")
        db.execute("DELETE FROM notes_fts")
        db.commit()
    d = drill(cfg)
    assert not d["ok"] and any("2 notes that existed when the backup started are not in the snapshot" in p for p in d["problems"])


@needs_perms
def test_unreadable_source_root_is_a_warning(tmp_path, make_cfg, store_for):
    parent = tmp_path / "locked"
    (parent / "src").mkdir(parents=True)
    (parent / "src" / "n.md").write_text("# N\nwombat\n")
    cfg = make_cfg(f'[memory.projects.global]\nsources = ["{parent / "src"}"]\n')
    s = store_for(cfg)
    s.write(GLOBAL, "Own", "wombat own", {})  # the write's refresh indexes the source too
    assert len(s.search("wombat", [GLOBAL])) == 2
    parent.chmod(0)
    try:
        r = s.refresh(force=True)
        assert r["removed"] == 0 and r["warnings"] >= 1
        assert len(s.search("wombat", [GLOBAL])) == 2
        b = s.backup()
        assert not b["ok"] and b["snapshot"]
        d = drill(cfg)
        assert not d["ok"] and any("unreadable" in p for p in d["problems"])
    finally:
        parent.chmod(0o755)


def test_reader_backup_beside_a_stale_server_index(tmp_path, make_cfg, store_for):
    src = tmp_path / "src"
    src.mkdir()
    (src / "one.md").write_text("# One\nbilby\n")
    cfg = make_cfg(f'[memory.projects.global]\nsources = ["{src}"]\n')
    server = store_for(cfg)
    server.refresh(force=True)
    (src / "two.md").write_text("# Two\nbilby\n")  # the server has not refreshed yet
    let_file_clock_tick(cfg.data_dir, src / "two.md")
    reader = Store(cfg, take_lock=False)
    try:
        assert reader.backup()["ok"]
    finally:
        reader.close()
    d = drill(cfg)
    assert d["ok"] and d["checked"] == 2 and d["notices"] == ["1 note that existed when the backup started is not in the snapshot"]


def test_exact_id_supersedes_across_namespaces(tmp_path, make_cfg, git_repo):
    a = git_repo(tmp_path / "a", "git@github.com:o/a.git")
    mem = Memory(make_cfg())
    g = call(mem, "write", title="Global way", body="dingo global", global_note=True)
    call(mem, "write", title="Project way", body="dingo project", project_dir=str(a), supersedes=[g["id"]])
    assert [h["title"] for h in call(mem, "search", query="dingo", project_dir=str(a))["results"]] == ["Project way"]
    # outside the project the superseding note is not visible, so the global note stays
    assert [h["title"] for h in call(mem, "search", query="dingo")["results"]] == ["Global way"]
    mem.close()


@pytest.mark.parametrize("hard_links", [True, False])
def test_same_title_same_day_never_overwrites(make_cfg, store_for, monkeypatch, hard_links):
    if not hard_links:
        def no_link(*a, **k):
            raise PermissionError("no hard links here")
        monkeypatch.setattr(os, "link", no_link)
    s = store_for(make_cfg())
    first = s.write(GLOBAL, "Same", "version one", {})
    second = s.write(GLOBAL, "Same", "version two", {})
    assert second["path"].endswith("-same-2.md")
    assert "version one" in open(first["path"]).read() and "version two" in open(second["path"]).read()


def test_fts_only_corruption_is_rebuilt(make_cfg, store_for):
    cfg = make_cfg()
    s = store_for(cfg)
    for i in range(30):
        s.write(GLOBAL, f"Note {i}", "kiwi " * 50, {})
    s.close()
    with contextlib.closing(sqlite3.connect(cfg.db_path)) as db:
        db.execute("UPDATE notes_fts_data SET block = zeroblob(length(block)) WHERE id > 1")
        db.commit()
    s2 = store_for(cfg)
    assert s2.recovered
    assert len(s2.search("kiwi", [GLOBAL], limit=50)) == 30


def test_full_backup_disk_warns_but_never_blocks_a_write(make_cfg, store_for, monkeypatch):
    cfg = make_cfg()
    cfg.min_free_gb = 1
    monkeypatch.setattr(Store, "free_gb", staticmethod(lambda p: 0.0 if str(p).startswith(str(cfg.backup_dir)) else 99.0))
    s = store_for(cfg)
    out = s.write(GLOBAL, "Saved", "still lands", {})
    assert out["path"]
    with pytest.raises(DiskFullError):
        s.backup()


def test_copy_never_recreates_a_missing_backup_root(tmp_path):
    from titrate.memory import notes
    src = tmp_path / "n.md"
    src.write_text("x")
    root = tmp_path / "unmounted"
    with pytest.raises(FileNotFoundError):
        notes.copy_durable(src, root / "notes" / "n.md", root=root)
    assert not root.exists()


def test_status_shows_only_visible_namespace_warnings(make_cfg, store_for):
    s = store_for(make_cfg())
    s.index_warnings = [(GLOBAL, "global problem"), ("github.com/o/secret", "/home/user/secret/path.md: denied")]
    assert s.health([GLOBAL])["index_warnings"] == ["global problem"]


def test_drill_passes_after_a_write_that_follows_the_backup(make_cfg, store_for):
    cfg = make_cfg()
    s = store_for(cfg)
    s.write(GLOBAL, "Before", "quokka", {})
    s.backup()
    s.write(GLOBAL, "After", "quokka", {})  # copied to the backup at once, but not in the snapshot
    d = drill(cfg)
    assert d["ok"], d["problems"]


@needs_perms
def test_unreachable_backup_dir_never_blocks_a_write(tmp_path, make_cfg, store_for):
    cfg = make_cfg()
    s = store_for(cfg)
    locked = tmp_path / "mnt"
    (locked / "b").mkdir(parents=True)
    cfg.backup_dir = locked / "b"
    locked.chmod(0)
    try:
        out = s.write(GLOBAL, "Saved", "numbat", {})
        assert out["backup"] is None and any("not reachable" in w for w in out["warnings"])
        assert s.search("numbat", [GLOBAL])
        assert any("not reachable" in p for p in s.health([GLOBAL])["backup_problems"])
    finally:
        locked.chmod(0o755)


@needs_perms
def test_unreachable_write_dir_does_not_stop_startup(tmp_path, make_cfg, store_for):
    locked = tmp_path / "locked"
    locked.mkdir()
    cfg = make_cfg(f'[memory.projects.p]\nmatch = ["path:{tmp_path / "proj"}"]\nwrite_dir = "{locked / "notes"}"\n')
    locked.chmod(0)
    try:
        s = store_for(cfg)
        assert s.locked
    finally:
        locked.chmod(0o755)


def test_backup_reports_a_vanished_backup_side(make_cfg, store_for, monkeypatch):
    from titrate.memory import notes
    cfg = make_cfg()
    s = store_for(cfg)
    s.write(GLOBAL, "Kept", "possum", {})
    for f in (cfg.backup_dir / "notes").rglob("*.md"):
        f.unlink()

    real = notes.copy_durable

    def gone(src, dst, root=None):
        if dst.suffix == ".md":
            raise FileNotFoundError("temp file swept")
        return real(src, dst, root=root)
    monkeypatch.setattr(notes, "copy_durable", gone)
    out = s.backup()
    assert not out["ok"] and out["failed"]


def test_failed_swap_leaves_no_empty_note(make_cfg, store_for, monkeypatch):
    def no_link(*a, **k):
        raise PermissionError("no hard links here")

    def no_replace(*a, **k):
        raise OSError("rename refused")
    cfg = make_cfg()
    s = store_for(cfg)
    monkeypatch.setattr(os, "link", no_link)
    monkeypatch.setattr(os, "replace", no_replace)
    with pytest.raises(OSError):
        s.write(GLOBAL, "Lost", "echidna", {})
    assert not list(cfg.write_dir(GLOBAL).glob("*.md"))


def test_sweep_removes_only_its_own_temp_files(make_cfg, store_for, monkeypatch):
    import time as _time
    cfg = make_cfg()
    wd = cfg.write_dir(GLOBAL)
    wd.mkdir(parents=True)
    ours, theirs = wd / ".kmcp-abc123.tmp", wd / ".editor-swap.tmp"
    ours.write_text("x")
    theirs.write_text("y")
    real = _time.time
    monkeypatch.setattr(_time, "time", lambda: real() + 3 * 86400)
    store_for(cfg)
    assert not ours.exists() and theirs.exists()


def test_scoped_status_hides_machine_wide_drill_counts(two_projects):
    cfg, store, mem, a, _ = two_projects
    call(mem, "write", title="Any", body="any", project_dir=str(a))
    store.backup()
    drill(cfg)
    st = call(mem, "status", project_dir=str(a))
    assert st["last_drill"].split()[1] == "PASS" and "checked=" not in st["last_drill"]


@needs_perms
def test_unreachable_namespace_folder_does_not_stop_startup(tmp_path, make_cfg, store_for):
    cfg = make_cfg()
    target = tmp_path / "elsewhere"
    (target / "inner").mkdir(parents=True)
    (cfg.data_dir / "notes").mkdir(parents=True)
    (cfg.data_dir / "notes" / "linked").symlink_to(target / "inner")
    target.chmod(0)
    try:
        s = store_for(cfg)
        s.write(GLOBAL, "Fine", "bandicoot", {})
        assert s.search("bandicoot", [GLOBAL])
        assert not s.backup()["ok"]
        assert not drill(cfg)["ok"]
    finally:
        target.chmod(0o755)


def test_sweep_leaves_foreign_snapshot_names_in_write_dirs(tmp_path, make_cfg, store_for, monkeypatch):
    import time as _time
    wd = tmp_path / "own-notes"
    wd.mkdir()
    cfg = make_cfg(f'[memory.projects.p]\nmatch = ["path:{tmp_path / "proj"}"]\nwrite_dir = "{wd}"\n')
    theirs = wd / ".snapshot-otherapp.db"
    theirs.write_text("y")
    real = _time.time
    monkeypatch.setattr(_time, "time", lambda: real() + 3 * 86400)
    store_for(cfg)
    assert theirs.exists()


def test_note_copied_in_with_an_old_mtime_after_the_backup_is_pending(tmp_path, make_cfg, store_for):
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.md").write_text("# A\nwallaby\n")
    cfg = make_cfg(f'[memory.projects.global]\nsources = ["{src}"]\n')
    s = store_for(cfg)
    s.backup()
    late = src / "late.md"
    late.write_text("# Late\nwallaby\n")
    os.utime(late, (0, 0))  # like cp -p or rsync -a
    d = drill(cfg)
    assert d["ok"] and d["pending"] == 1, d["problems"]


def test_scoped_status_hides_the_recovery_reason(make_cfg, store_for, tmp_path):
    cfg = make_cfg()
    store_for(cfg).close()
    cfg.db_path.write_bytes(b"not a database" * 100)
    s = store_for(cfg)
    assert s.recovered
    st = Memory.__new__(Memory)
    st.cfg, st.store = cfg, s
    st = st.status()
    assert st["recovered"] == "index rebuilt from the notes at startup"


def test_missing_configured_write_dir_fails_the_write(tmp_path, make_cfg, store_for, git_repo):
    a = git_repo(tmp_path / "a", None)
    wd = tmp_path / "unmounted" / "notes"
    cfg = make_cfg(f'[memory.projects.p]\nmatch = ["path:{a}"]\nwrite_dir = "{wd}"\n')
    s = store_for(cfg)
    with pytest.raises(FileNotFoundError):
        s.write("p", "Lost", "cassowary", {})
    assert not (tmp_path / "unmounted").exists()


def test_drill_checks_the_newest_snapshot_by_write_time(make_cfg, store_for):
    cfg = make_cfg()
    s = store_for(cfg)
    s.write(GLOBAL, "One", "emu", {})
    s.backup()
    stale = cfg.backup_dir / "snapshots" / "index-99991231-235959.db"  # sorts last by name, but is older
    stale.write_bytes(b"garbage")
    os.utime(stale, (1, 1))
    assert drill(cfg)["ok"]


def test_note_is_saved_before_any_backup_disk_check(make_cfg, store_for, monkeypatch):
    from titrate.memory import notes
    cfg = make_cfg()
    s = store_for(cfg)
    order = []
    real_create, real_check = notes.create_new, Store.disk_check
    monkeypatch.setattr(notes, "create_new", lambda *a, **k: (order.append("save"), real_create(*a, **k))[1])
    monkeypatch.setattr(Store, "disk_check", lambda self, *a: (order.append("disk"), real_check(self, *a))[1])
    s.write(GLOBAL, "Order", "kookaburra", {})
    assert order[0] == "save"


@needs_byte_names
def test_non_utf8_file_name_is_a_warning(tmp_path, make_cfg, store_for):
    src = tmp_path / "src"
    src.mkdir()
    (src / "fine.md").write_text("# Fine\ngalah\n")
    with open(os.path.join(os.fsencode(src), b"caf\xe9.md"), "w") as f:
        f.write("# Latin\ngalah\n")
    cfg = make_cfg(f'[memory.projects.global]\nsources = ["{src}"]\n')
    s = store_for(cfg)
    r = s._safe_refresh(force=True)
    assert "error" not in r and r["warnings"] == 1
    assert [h["title"] for h in s.search("galah", [GLOBAL])] == ["Fine"]
    json.dumps(s.health())  # the warning is printable
    assert not s.backup()["ok"]
    assert not drill(cfg)["ok"]


@needs_byte_names
def test_non_utf8_namespace_folder_is_ignored(make_cfg, store_for):
    cfg = make_cfg()
    (cfg.data_dir / "notes").mkdir(parents=True)
    os.mkdir(os.path.join(os.fsencode(cfg.data_dir / "notes"), b"caf\xe9"))
    s = store_for(cfg)
    s.write(GLOBAL, "Ok", "lorikeet", {})
    warnings = s.health()["index_warnings"]
    assert any("ignored folder" in w and "\\xe9" in w for w in warnings)
    s.backup()
    assert drill(cfg)["ok"]


@needs_perms
def test_unlistable_notes_folder_keeps_project_notes(tmp_path, make_cfg, store_for, git_repo):
    a = git_repo(tmp_path / "a", "git@github.com:me/mem.git")
    cfg = make_cfg()
    mem = Memory(cfg)
    s = mem.store
    w = call(mem, "write", title="App note", body="cockatoo", project_dir=str(a))
    notes_dir = cfg.data_dir / "notes"
    notes_dir.chmod(0o311)  # entries reachable, listing denied
    try:
        r = s.refresh(force=True)
        assert r["removed"] == 0
        assert s.search("cockatoo", [w["namespace"]])
        assert not s.backup()["ok"]
        with open(w["backup"], "a") as f:
            f.write("rot")
        d = drill(cfg)
        assert not d["ok"] and any("cannot be listed" in p for p in d["problems"])
        assert d["checked"] == 1 and any("backup copy differs" in p for p in d["problems"])
    finally:
        notes_dir.chmod(0o755)


@needs_byte_names
def test_deleted_note_beside_a_non_utf8_name_is_removed(tmp_path, make_cfg, store_for):
    src = tmp_path / "src"
    src.mkdir()
    (src / "keep.md").write_text("# Keep\nquokka\n")
    (src / "old.md").write_text("# Old\nquokka\n")
    with open(os.path.join(os.fsencode(src), b"caf\xe9.md"), "w") as f:
        f.write("# Latin\nquokka\n")
    cfg = make_cfg(f'[memory.projects.global]\nsources = ["{src}"]\n')
    s = store_for(cfg)
    s.refresh(force=True)
    (src / "old.md").unlink()
    r = s.refresh(force=True)
    assert r["removed"] == 1 and r["warnings"] == 1
    assert [h["title"] for h in s.search("quokka", [GLOBAL])] == ["Keep"]


def test_vanished_configured_source_keeps_its_notes_and_fails_loudly(tmp_path, make_cfg, store_for):
    src = tmp_path / "usb"
    src.mkdir()
    (src / "n.md").write_text("# On the drive\nnumbat\n")
    cfg = make_cfg(f'[memory.projects.global]\nsources = ["{src}"]\n')
    s = store_for(cfg)
    s.refresh(force=True)
    s.backup()
    (src / "n.md").rename(tmp_path / "n.md")
    src.rmdir()  # unmounted and its mount point removed
    r = s.refresh(force=True)
    assert r["removed"] == 0 and r["warnings"] == 1
    assert s.search("numbat", [GLOBAL])
    assert any("does not exist" in w for w in s.health([GLOBAL])["index_warnings"])
    assert not s.backup()["ok"]
    d = drill(cfg)
    assert not d["ok"] and any("does not exist" in p for p in d["problems"])


@needs_perms
def test_write_to_a_new_project_while_notes_folder_is_unlistable(tmp_path, make_cfg, store_for, git_repo):
    a = git_repo(tmp_path / "a", "git@github.com:me/new.git")
    cfg = make_cfg()
    mem = Memory(cfg)
    s = mem.store
    call(mem, "write", title="First", body="kowari", global_note=True)
    notes_dir = cfg.data_dir / "notes"
    notes_dir.chmod(0o311)
    try:
        w = call(mem, "write", title="New project", body="kowari", project_dir=str(a))
        assert not any("cannot list" in x for x in w["warnings"])  # that warning belongs to global, not this project
        assert s.search("kowari", [w["namespace"]])
        assert s.get(w["id"], [w["namespace"]])["title"] == "New project"
    finally:
        notes_dir.chmod(0o755)


def test_notes_in_a_folder_that_is_not_a_namespace_fail_backup_and_drill(make_cfg, store_for):
    cfg = make_cfg()
    stray = cfg.data_dir / "notes" / "My Notes"
    stray.mkdir(parents=True)
    (stray / "lost.md").write_text("# Lost\ndibbler\n")
    s = store_for(cfg)
    s.write(GLOBAL, "Ok", "dibbler", {})
    b = s.backup()
    assert not b["ok"] and any("My Notes" in f for f in b["failed"])
    d = drill(cfg)
    assert not d["ok"] and any("hold notes" in p for p in d["problems"])


@needs_perms
def test_line_break_in_a_file_name_keeps_drill_log_one_line(tmp_path, make_cfg, store_for):
    src = tmp_path / "src"
    src.mkdir()
    bad = src / "x\nsecret words.md"
    bad.write_text("# X\n")
    cfg = make_cfg(f'[memory.projects.global]\nsources = ["{src}"]\n')
    s = store_for(cfg)
    s.backup()
    bad.chmod(0)
    try:
        d = drill(cfg)
        assert not d["ok"] and all("\n" not in p for p in d["problems"])
        lines = (cfg.data_dir / "drill.log").read_text().splitlines()
        assert len(lines) == 1 and lines[0].split()[1] == "FAIL"
    finally:
        bad.chmod(0o644)


def test_notes_in_the_default_folder_stay_after_write_dir_is_configured(tmp_path, make_cfg, store_for):
    s = store_for(make_cfg())
    w = s.write(GLOBAL, "Before", "potoroo", {})
    s.close()
    wd = tmp_path / "wd"
    wd.mkdir()
    cfg = make_cfg(f'[memory.projects.global]\nwrite_dir = "{wd}"\n')
    s = store_for(cfg)
    r = s.refresh(force=True)
    assert r["removed"] == 0
    assert [h["id"] for h in s.search("potoroo", [GLOBAL])] == [w["id"]]
    s.write(GLOBAL, "After", "potoroo", {})
    assert s.backup()["ok"]
    d = drill(cfg)
    assert d["ok"] and d["checked"] == 2


def test_loose_note_in_the_notes_folder_fails_backup_and_drill(make_cfg, store_for):
    cfg = make_cfg()
    s = store_for(cfg)
    s.write(GLOBAL, "Ok", "bettong", {})
    (cfg.data_dir / "notes" / "loose.md").write_text("# Loose\nbettong\n")
    s.refresh(force=True)
    assert any("ignored file" in w for w in s.health()["index_warnings"])
    b = s.backup()
    assert not b["ok"] and any("loose.md" in f for f in b["failed"])
    d = drill(cfg)
    assert not d["ok"] and any("hold notes" in p for p in d["problems"])


def test_a_real_eilseq_listing_error_keeps_rows(tmp_path, make_cfg, store_for, monkeypatch):
    src = tmp_path / "src"
    (src / "sub").mkdir(parents=True)
    (src / "sub" / "a.md").write_text("# A\nmardo\n")
    cfg = make_cfg(f'[memory.projects.global]\nsources = ["{src}"]\n')
    s = store_for(cfg)
    s.refresh(force=True)
    real = os.scandir

    def scandir(p="."):
        if os.fspath(p).endswith("sub"):
            raise OSError(84, "Invalid or incomplete multibyte or wide character", os.fspath(p))
        return real(p)

    monkeypatch.setattr(os, "scandir", scandir)
    r = s.refresh(force=True)
    assert r["removed"] == 0 and r["warnings"] == 1
    assert s.search("mardo", [GLOBAL])


@needs_perms
def test_unreadable_ignored_folder_counts_as_holding_notes(make_cfg, store_for):
    cfg = make_cfg()
    odd = cfg.data_dir / "notes" / "My Notes"
    odd.mkdir(parents=True)
    (odd / "n.md").write_text("# N\n")
    s = store_for(cfg)
    s.write(GLOBAL, "Ok", "antechinus", {})
    odd.chmod(0)
    try:
        assert not s.backup()["ok"]
        assert not drill(cfg)["ok"]
    finally:
        odd.chmod(0o755)


@needs_byte_names
def test_non_utf8_snapshot_name_does_not_crash_the_drill(make_cfg, store_for):
    cfg = make_cfg()
    s = store_for(cfg)
    s.write(GLOBAL, "Ok", "phascogale", {})
    s.backup()
    bad = os.path.join(os.fsencode(cfg.backup_dir / "snapshots"), b"index-\xff.db")
    with open(bad, "wb") as f:
        f.write(b"not a database")
    os.utime(bad, (2**31, 2**31))  # newest
    d = drill(cfg)
    assert not d["ok"]
    assert (cfg.data_dir / "drill.log").read_text(encoding="utf-8", errors="replace").count("\n") == 1


def test_configured_folder_under_notes_is_not_stranded(tmp_path, make_cfg, store_for):
    team = tmp_path / "data" / "notes" / "Team Notes"
    team.mkdir(parents=True)
    (team / "x.md").write_text("# X\nwaratah\n")
    cfg = make_cfg(f'[memory.projects.global]\nwrite_dir = "{team}"\n')
    s = store_for(cfg)
    s.refresh(force=True)
    assert s.search("waratah", [GLOBAL])
    assert s.backup()["ok"]
    assert drill(cfg)["ok"]


def test_ignored_folder_holding_only_skipped_files_is_not_stranded(make_cfg, store_for):
    cfg = make_cfg()
    stuff = cfg.data_dir / "notes" / "My Stuff"
    (stuff / "node_modules" / "pkg").mkdir(parents=True)
    (stuff / "node_modules" / "pkg" / "README.md").write_text("# readme\n")
    (stuff / ".draft.md").write_text("# draft\n")
    s = store_for(cfg)
    s.write(GLOBAL, "Ok", "banksia", {})
    assert s.backup()["ok"]
    assert drill(cfg)["ok"]


@needs_symlinks
def test_dangling_link_loose_in_notes_folder_is_only_a_warning(tmp_path, make_cfg, store_for):
    cfg = make_cfg()
    s = store_for(cfg)
    s.write(GLOBAL, "Ok", "grevillea", {})
    (cfg.data_dir / "notes" / "gone.md").symlink_to(tmp_path / "nowhere.md")
    s.refresh(force=True)
    assert any("dangling symlink" in w for w in s.health()["index_warnings"])
    assert s.backup()["ok"]
    assert drill(cfg)["ok"]


@needs_symlinks
def test_configured_folder_under_a_symlinked_notes_folder_is_not_stranded(tmp_path, make_cfg, store_for):
    disk = tmp_path / "disk" / "notes"
    (disk / "Team Notes").mkdir(parents=True)
    (disk / "Team Notes" / "x.md").write_text("# X\nboronia\n")
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "notes").symlink_to(disk)
    cfg = make_cfg(f'[memory.projects.global]\nwrite_dir = "{tmp_path / "data" / "notes" / "Team Notes"}"\n')
    s = store_for(cfg)
    s.refresh(force=True)
    assert s.search("boronia", [GLOBAL])
    assert s.backup()["ok"] and drill(cfg)["ok"]


@needs_symlinks
def test_configured_link_under_notes_is_not_stranded(tmp_path, make_cfg, store_for):
    wiki = tmp_path / "srv" / "wiki"
    wiki.mkdir(parents=True)
    (wiki / "w.md").write_text("# W\nhakea\n")
    notes_dir = tmp_path / "data" / "notes"
    notes_dir.mkdir(parents=True)
    (notes_dir / "my.wiki").symlink_to(wiki)
    cfg = make_cfg(f'[memory.projects.global]\nsources = ["{notes_dir / "my.wiki"}"]\n')
    s = store_for(cfg)
    s.refresh(force=True)
    assert s.search("hakea", [GLOBAL])
    assert s.backup()["ok"] and drill(cfg)["ok"]


def test_configured_folder_nested_in_a_stray_folder(tmp_path, make_cfg, store_for):
    archive = tmp_path / "data" / "notes" / "Archive 2024"
    (archive / "team").mkdir(parents=True)
    (archive / "team" / "t.md").write_text("# T\ncorrea\n")
    cfg = make_cfg(f'[memory.projects.global]\nsources = ["{archive / "team"}"]\n')
    s = store_for(cfg)
    s.refresh(force=True)
    assert s.search("correa", [GLOBAL])
    assert s.backup()["ok"] and drill(cfg)["ok"]
    (archive / "other.md").write_text("# Other\n")  # not covered by the source: really stranded
    assert not s.backup()["ok"] and not drill(cfg)["ok"]


def test_configured_parent_of_the_notes_folder_covers_stray_folders(tmp_path, make_cfg, store_for):
    odd = tmp_path / "data" / "notes" / "Odd Folder"
    odd.mkdir(parents=True)
    (odd / "x.md").write_text("# X\nepacris\n")
    cfg = make_cfg(f'[memory.projects.global]\nsources = ["{tmp_path / "data" / "notes"}"]\n')
    s = store_for(cfg)
    s.refresh(force=True)
    assert s.search("epacris", [GLOBAL])
    assert s.backup()["ok"] and drill(cfg)["ok"]


def test_configured_parent_behind_a_hidden_folder_does_not_cover_notes(tmp_path, store_for):
    repo = tmp_path / "repo"
    odd = repo / ".kmcp" / "notes" / "Odd Folder"
    odd.mkdir(parents=True)
    (odd / "x.md").write_text("# X\n")
    (repo / "readme.md").write_text("# Repo\n")
    (tmp_path / "backup").mkdir()
    cfg = cfgmod.load({"memory": {"data_dir": str(repo / ".kmcp"), "backup_dir": str(tmp_path / "backup"),
                                  "refresh_seconds": 0, "min_free_gb": 0, "warn_free_gb": 0,
                                  "projects": {"global": {"sources": [str(repo)]}}}})
    s = store_for(cfg)
    s.refresh(force=True)
    assert not s.backup()["ok"] and not drill(cfg)["ok"]


@needs_symlinks
@pytest.mark.parametrize("target", ["node_modules/x.md", ".draft.md", "thing.txt"])
def test_link_to_a_file_the_indexer_skips_is_still_stranded(tmp_path, make_cfg, store_for, target):
    src = tmp_path / "src"
    (src / "node_modules").mkdir(parents=True)
    (src / target).write_text("# hidden from the indexer\n")
    notes_dir = tmp_path / "data" / "notes"
    notes_dir.mkdir(parents=True)
    configured = src / "thing.txt" if target == "thing.txt" else src
    cfg = make_cfg(f'[memory.projects.global]\nsources = ["{configured}"]\n')
    (notes_dir / "x.md").symlink_to(src / target)
    (notes_dir / "Odd Folder").mkdir()
    (notes_dir / "Odd Folder" / "y.md").symlink_to(src / target)
    s = store_for(cfg)
    b = s.backup()
    assert not b["ok"] and sum("not backed up" in f for f in b["failed"]) == 2
    assert not drill(cfg)["ok"]


@needs_symlinks
def test_link_into_a_namespace_folder_is_not_stranded(make_cfg, store_for):
    cfg = make_cfg()
    s = store_for(cfg)
    w = s.write(GLOBAL, "Real", "dryandra", {})
    notes_dir = cfg.data_dir / "notes"
    (notes_dir / "alias.md").symlink_to(w["path"])
    (notes_dir / "Odd Folder").symlink_to(notes_dir / "global")
    assert s.backup()["ok"] and drill(cfg)["ok"]


@needs_symlinks
def test_dangling_link_into_a_configured_source_still_warns(tmp_path, make_cfg, store_for):
    src = tmp_path / "src"
    src.mkdir()
    cfg = make_cfg(f'[memory.projects.global]\nsources = ["{src}"]\n')
    s = store_for(cfg)
    (cfg.data_dir / "notes").mkdir(parents=True, exist_ok=True)
    (cfg.data_dir / "notes" / "gone.md").symlink_to(src / "deleted.md")
    s.refresh(force=True)
    assert any("dangling symlink" in w for w in s.health()["index_warnings"])


@needs_symlinks
def test_source_path_that_became_a_symlink_after_load_still_covers(tmp_path, make_cfg, store_for):
    real = tmp_path / "real" / "src"
    real.mkdir(parents=True)
    (real / "n.md").write_text("# N\nisopogon\n")
    cfg = make_cfg(f'[memory.projects.global]\nsources = ["{tmp_path / "later" / "src"}"]\n')  # missing at load
    (tmp_path / "later").symlink_to(tmp_path / "real")
    (cfg.data_dir / "notes").mkdir(parents=True, exist_ok=True)
    (cfg.data_dir / "notes" / "x.md").symlink_to(real / "n.md")
    s = store_for(cfg)
    s.refresh(force=True)
    assert s.search("isopogon", [GLOBAL])
    assert s.backup()["ok"] and drill(cfg)["ok"]


@needs_symlinks
def test_namespace_folder_linked_to_a_note_does_not_cover_a_loose_link(tmp_path, make_cfg, store_for):
    target = tmp_path / "elsewhere" / "secret.md"
    target.parent.mkdir()
    target.write_text("# S\nbanksia\n")
    cfg = make_cfg()
    notes_dir = cfg.data_dir / "notes"
    notes_dir.mkdir(parents=True, exist_ok=True)
    (notes_dir / "global").symlink_to(target)  # walked as a file source without .md: the indexer skips it
    (notes_dir / "a.md").symlink_to(target)
    s = store_for(cfg)
    s.refresh(force=True)
    assert not s.search("banksia", [GLOBAL])
    assert not s.backup()["ok"] and not drill(cfg)["ok"]


@needs_symlinks
def test_md_file_source_that_became_a_link_to_a_non_md_file_still_covers(tmp_path, make_cfg, store_for):
    src = tmp_path / "x" / "note.md"
    src.parent.mkdir()
    src.write_text("# N\ngrevillea\n")
    cfg = make_cfg(f'[memory.projects.global]\nsources = ["{src}"]\n')
    data = tmp_path / "y" / "data"
    data.parent.mkdir()
    data.write_text("# N\ngrevillea\n")
    src.unlink()
    src.symlink_to(data)  # the indexer still walks note.md, so a loose link to the target is reached
    (cfg.data_dir / "notes").mkdir(parents=True, exist_ok=True)
    (cfg.data_dir / "notes" / "z.md").symlink_to(data)
    s = store_for(cfg)
    s.refresh(force=True)
    assert s.search("grevillea", [GLOBAL])
    assert s.backup()["ok"] and drill(cfg)["ok"]


def _dated_mem_store(tmp_path, make_cfg, store_for, files, oldest_first):
    s = mem_store(tmp_path, make_cfg, store_for, files)
    src = s.cfg.projects[GLOBAL].sources[0]
    for i, name in enumerate(oldest_first):
        os.utime(src / name, ns=(1000 + i * 1000, 1000 + i * 1000))
    s.refresh(force=True)
    return s


def test_list_order_type_filter_and_paging(tmp_path, make_cfg, store_for):
    s = _dated_mem_store(tmp_path, make_cfg, store_for, {
        "a.md": "---\nname: A\ntype: decision\n---\nbanksia a\n",
        "b.md": "---\nname: B\ntype: feedback\n---\nbanksia b\n",
        "c.md": "---\nname: C\ntype: decision\n---\nbanksia c\n",
    }, ["a.md", "b.md", "c.md"])  # c is the newest
    out = s.list([GLOBAL])
    assert [x["title"] for x in out["items"]] == ["C", "B", "A"] and out["has_more"] is False
    assert all(set(x) == {"id", "namespace", "title", "type", "date", "modified"} for x in out["items"])
    assert [x["title"] for x in s.list([GLOBAL], type_="decision")["items"]] == ["C", "A"]
    assert s.list([GLOBAL], type_="absent")["items"] == []
    assert [x["title"] for x in s.list([GLOBAL], limit=0)["items"]] == ["C"]  # clamped to 1
    first = s.list([GLOBAL], limit=2)
    second = s.list([GLOBAL], limit=2, offset=2)
    assert [x["title"] for x in first["items"]] == ["C", "B"] and first["has_more"] is True
    assert [x["title"] for x in second["items"]] == ["A"] and second["has_more"] is False
    assert s.list([GLOBAL], limit=0, offset=3) == {"items": [], "has_more": False}


def test_list_superseded_hidden_and_offset_counts_visible_rows(tmp_path, make_cfg, store_for):
    s = _dated_mem_store(tmp_path, make_cfg, store_for, {
        "old.md": "# Old\nboronia old\n",
        "new.md": "---\nname: New\nsupersedes: old\n---\nboronia new\n",
        "a.md": "# A\nboronia a\n",
        "b.md": "# B\nboronia b\n",
    }, ["old.md", "new.md", "b.md", "a.md"])  # hidden Old sits before New in the raw order
    assert [x["title"] for x in s.list([GLOBAL])["items"]] == ["A", "B", "New"]
    assert [x["title"] for x in s.list([GLOBAL], include_superseded=True)["items"]] == ["A", "B", "New", "Old"]
    # an offset of one visible row skips New, not the hidden Old ahead of it
    page = s.list([GLOBAL], limit=1, offset=1)
    assert [x["title"] for x in page["items"]] == ["B"] and page["has_more"] is True


def test_types_counts_per_type(tmp_path, make_cfg, store_for):
    s = mem_store(tmp_path, make_cfg, store_for, {
        "a.md": "---\nname: A\ntype: decision\n---\ncorrea a\n",
        "b.md": "---\nname: B\ntype: feedback\n---\ncorrea b\n",
        "c.md": "---\nname: C\ntype: decision\n---\ncorrea c\n",
        "d.md": "# D\ncorrea d\n",
    })
    s.refresh(force=True)
    assert s.types([GLOBAL]) == {"decision": 2, "feedback": 1, "": 1}
    assert s.types() == s.types([GLOBAL])  # None means every namespace, as in counts()
    assert s.types(["absent"]) == {}


def test_recent_type_filter_and_superseded(tmp_path, make_cfg, store_for):
    s = _dated_mem_store(tmp_path, make_cfg, store_for, {
        "old.md": "# Old\nepacris old\n",
        "new.md": "---\nname: New\nsupersedes: old\n---\nepacris new\n",
        "other.md": "---\nname: Other\ntype: feedback\n---\nepacris other\n",
    }, ["old.md", "new.md", "other.md"])
    assert [h["title"] for h in s.recent([GLOBAL])] == ["Other", "New", "Old"]  # old behaviour is the default
    assert [h["title"] for h in s.recent([GLOBAL], type_="feedback")] == ["Other"]
    assert [h["title"] for h in s.recent([GLOBAL], include_superseded=False)] == ["Other", "New"]
    assert s.recent([GLOBAL], type_="absent") == []


def test_list_uses_one_statement_without_limit_or_offset(tmp_path, make_cfg, store_for, monkeypatch):
    s = _dated_mem_store(tmp_path, make_cfg, store_for, {
        "a.md": "# A\nbanksia a\n",
        "b.md": "# B\nbanksia b\n",
    }, ["a.md", "b.md"])
    executed, real, close = [], s.db.execute, s.db.close

    class Spy:
        def execute(self, sql, *args):
            executed.append(sql)
            return real(sql, *args)

        def close(self):
            close()

    s._safe_refresh = lambda *a, **k: {}
    s.db = Spy()
    out = s.list([GLOBAL], limit=1, include_superseded=True)
    assert len(executed) == 1 and "LIMIT" not in executed[0] and "OFFSET" not in executed[0]
    assert [x["title"] for x in out["items"]] == ["B"] and out["has_more"] is True


def test_list_untyped_type_filter_and_empty_type_value(tmp_path, make_cfg, store_for):
    s = mem_store(tmp_path, make_cfg, store_for, {
        "a.md": "---\nname: A\ntype: decision\n---\nbanksia a\n",
        "b.md": "# B\nbanksia b\n",
    })
    s.refresh(force=True)
    assert s.types() == {"decision": 1, "": 1}
    untyped = s.list([GLOBAL], type_="")
    assert [x["title"] for x in untyped["items"]] == ["B"]
    assert all(x["type"] == "" for x in untyped["items"])
    assert len(s.list([GLOBAL])["items"]) == 2
    assert [x["title"] for x in s.list([GLOBAL], type_="decision")["items"]] == ["A"]


def test_recent_keeps_the_mcp_item_shape_for_untyped_notes(tmp_path, make_cfg, store_for):
    s = mem_store(tmp_path, make_cfg, store_for, {
        "typed.md": "---\nname: Typed\ntype: decision\n---\nepacris typed\n",
        "bare.md": "# Bare\nepacris bare\n",
    })
    out = s.recent([GLOBAL])
    assert all(set(h) == {"id", "namespace", "title", "type", "date"} for h in out)
    assert {h["type"] for h in out} == {"decision", None}
    assert all(x["type"] != "" for x in out)


def test_get_max_chars_reads_only_limit_plus_one(make_cfg, store_for, monkeypatch):
    s = store_for(make_cfg())
    w = s.write(GLOBAL, "Long", "z" * 100, {})
    real, sizes = open, []

    def counting_open(*args, **kwargs):
        f = real(*args, **kwargs)

        class Counted:
            def read(self, n=-1):
                sizes.append(n)
                return f.read(n)

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                f.close()

        return Counted()

    monkeypatch.setattr(storemod, "open", counting_open, raising=False)
    note = s.get(w["id"], [GLOBAL], max_chars=10)
    assert sizes == [11] and len(note["text"]) == 11  # the CLI slices to one million
    assert len(s.get(w["id"], [GLOBAL])["text"]) > 10  # the MCP call still reads the whole note


def _stuck_temp_files(monkeypatch):
    """Windows scanners can hold a fresh temp file open, so removing it fails after the note is saved."""
    real = Path.unlink

    def unlink(self, missing_ok=False):
        if self.name.startswith(notes.TMP_PREFIX):
            raise PermissionError(13, "in use by another process", str(self))
        return real(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", unlink)


def test_a_temp_file_that_cannot_be_removed_never_fails_a_saved_note(make_cfg, store_for, monkeypatch):
    s = store_for(make_cfg())
    _stuck_temp_files(monkeypatch)
    out = s.write(GLOBAL, "Saved", "wombat", {})
    assert Path(out["path"]).read_text(encoding="utf-8").endswith("wombat\n")
    assert [p.name for p in s.cfg.write_dir(GLOBAL).glob("*.md")] == [Path(out["path"]).name]
    assert notes.copy_new(b"# Copy\n", s.cfg.write_dir(GLOBAL) / "copy.md", 1_000_000_000) is True


@pytest.mark.skipif(os.name == "nt", reason="no POSIX file modes")
def test_the_data_folder_is_private(make_cfg, store_for):
    s = store_for(make_cfg())
    assert s.cfg.data_dir.stat().st_mode & 0o777 == 0o700


@pytest.fixture
def usual_umask():
    old = os.umask(0o022)   # the common default, under which new files are readable by everyone
    yield
    os.umask(old)


@pytest.mark.skipif(os.name == "nt", reason="no POSIX file modes")
def test_every_file_and_folder_titrate_creates_for_memory_is_private(make_cfg, store_for, usual_umask):
    from titrate.memory import team, usage

    s = store_for(make_cfg())
    d = s.cfg.data_dir
    s.write(GLOBAL, "Kafka lag", "the billing consumer lags", {})
    team.save_registry(d, {})
    rec = usage.Recorder(s.cfg)
    rec._conn()
    rec.close()
    assert s.maybe_backup(0.0001)["drill"]["ok"]
    files = [d / "index.db", d / "usage.db", d / team.REGISTRY, d / "drill.log", d / "writer.lock", d / "backup.stamp"]
    files += [p for p in (d / "index.db-wal", d / "index.db-shm", d / "usage.db-wal") if p.exists()]
    assert {p.name: p.stat().st_mode & 0o777 for p in files} == {p.name: 0o600 for p in files}
    backups = list(s.cfg.backup_dir.rglob("*"))
    assert {p.stat().st_mode & 0o777 for p in backups if p.is_dir()} == {0o700}
    assert {p.stat().st_mode & 0o777 for p in backups if p.is_file()} == {0o600}
    assert storemod.exposed(d) is None


@pytest.mark.skipif(os.name == "nt", reason="no POSIX file modes")
def test_an_existing_data_folder_keeps_its_mode_and_check_and_doctor_warn(make_cfg, usual_umask, capsys):
    from titrate import cli, doctor

    cfg = make_cfg()
    cfg.data_dir.mkdir(mode=0o755)
    Store(cfg).close()
    (cfg.data_dir / "index.db").chmod(0o644)   # as an older Titrate or knowledge-mcp left it
    assert cli.main(["memory", "check"]) == 0
    assert cfg.data_dir.stat().st_mode & 0o777 == 0o755   # never changed behind the user's back
    warning = storemod.exposed(cfg.data_dir)
    assert f"can list {cfg.data_dir} and read index.db;" in warning and "chmod -R go-rwx" in warning
    # while check has the index open, its -wal and -shm files (as readable as index.db) are named too
    assert [w for w in json.loads(capsys.readouterr().out)["warnings"] if "read index.db, index.db-" in w]
    assert f"Warning: {warning}" in doctor.render_memory(doctor.memory_report())
    cfg.data_dir.chmod(0o711)   # others may open a file they can name, not list them
    warning = storemod.exposed(cfg.data_dir)
    assert warning.startswith("other users of this machine can read index.db") and f" in {cfg.data_dir};" in warning
    cfg.data_dir.chmod(0o700)   # nobody else gets in, whatever the files inside allow
    assert storemod.exposed(cfg.data_dir) is None
    assert "Warning" not in doctor.render_memory(doctor.memory_report())


def test_free_space_warnings_use_the_same_check_as_writes(make_cfg, store_for, monkeypatch):
    cfg = make_cfg()
    cfg.warn_free_gb = 15
    s = store_for(cfg)
    monkeypatch.setattr(Store, "free_gb", staticmethod(lambda p: 1.0))
    assert s.disk_check() == (1.0, [f"low disk space: 1.0 GB free at {cfg.data_dir}",
                                    f"low disk space: 1.0 GB free at {cfg.backup_dir}"])
    assert not hasattr(Store, "drill")  # the module-level drill(cfg) is the one entry point
