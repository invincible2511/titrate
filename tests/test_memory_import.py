import os
from pathlib import Path

import pytest

from titrate import cli
from titrate.memory import settings as cfgmod
from titrate.memory.api import Memory, import_notes
from titrate.memory.settings import GLOBAL
from titrate.memory.store import Store

PROJECT = "github.com/o/r"


@pytest.fixture
def kmcp(tmp_path):
    """A knowledge-mcp data folder: written through the same store code, which keeps its format."""
    data = tmp_path / "kmcp"
    cfg = cfgmod.Config(data_dir=data, min_free_gb=0, warn_free_gb=0, refresh_seconds=0)
    s = Store(cfg)
    try:
        old = s.write(GLOBAL, "Port is 8080", "quokka port 8080", {"type": "decision"})
        s.write(GLOBAL, "Port is 9090", "quokka port 9090", {"supersedes": [old["id"]]})
        s.write(PROJECT, "Deploy steps", "numbat deploy", {"tags": ["ops"]})
    finally:
        s.close()
    old_time = 1_600_000_000_000_000_000
    for p in (data / "notes").rglob("*.md"):
        os.utime(p, ns=(old_time, old_time))
    return data


def tree(root):
    return {p.relative_to(root).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns)
            for p in sorted(root.rglob("*")) if p.is_file()}


def test_import_copies_the_notes_and_indexes_them(kmcp, make_cfg):
    cfg = make_cfg()
    out = import_notes(cfg, kmcp)
    assert (out["copied"], out["unchanged"], out["conflicts"], out["skipped"]) == (3, 0, [], [])
    assert out["indexed"]["added"] == 3
    mem = Memory(cfg)
    try:
        assert mem.store.counts() == {GLOBAL: 2, PROJECT: 1}
        assert [h["title"] for h in mem.search("numbat", namespaces=[PROJECT])["results"]] == ["Deploy steps"]
        # recent keeps the order the notes had: their modification times come along
        assert all(i["modified"].startswith("2020-09-13") for i in mem.store.list([GLOBAL, PROJECT])["items"])
    finally:
        mem.close()


def test_import_never_changes_the_source(kmcp, make_cfg):
    before = tree(kmcp)
    import_notes(make_cfg(), kmcp)
    import_notes(make_cfg(), kmcp)
    assert tree(kmcp) == before


def test_superseded_notes_stay_hidden_after_the_move(kmcp, make_cfg):
    cfg = make_cfg()
    import_notes(cfg, kmcp)
    mem = Memory(cfg)
    try:
        assert [h["title"] for h in mem.search("quokka port")["results"]] == ["Port is 9090"]
        newer = next(cfg.write_dir(GLOBAL).glob("*port-is-9090.md")).read_text(encoding="utf-8")
        older_id = next(h["id"] for h in mem.search("quokka", include_superseded=True)["results"]
                        if h["title"] == "Port is 8080")
        assert older_id in newer
    finally:
        mem.close()
    assert older_id not in next((kmcp / "notes" / GLOBAL).glob("*port-is-9090.md")).read_text(encoding="utf-8")


def test_running_it_again_adds_no_duplicates(kmcp, make_cfg):
    cfg = make_cfg()
    import_notes(cfg, kmcp)
    files = tree(cfg.data_dir / "notes")
    out = import_notes(cfg, kmcp)
    assert (out["copied"], out["unchanged"], out["conflicts"]) == (0, 3, [])
    assert out["indexed"] == {"added": 0, "changed": 0, "removed": 0, "warnings": 0}
    assert tree(cfg.data_dir / "notes") == files


def test_a_different_note_with_the_same_name_is_kept_and_reported(kmcp, make_cfg):
    cfg = make_cfg()
    name = next((kmcp / "notes" / GLOBAL).glob("*port-is-8080.md")).name
    mine = cfg.write_dir(GLOBAL) / name
    mine.parent.mkdir(parents=True)
    mine.write_text("# Mine\nmy own note\n", encoding="utf-8")
    out = import_notes(cfg, kmcp)
    assert out["copied"] == 2 and out["conflicts"] == [f"{GLOBAL}/{name}"]
    assert mine.read_text(encoding="utf-8") == "# Mine\nmy own note\n"


def test_folders_that_are_not_namespaces_are_skipped_and_named(kmcp, make_cfg):
    (kmcp / "notes" / "My Notes").mkdir()
    (kmcp / "notes" / "My Notes" / "x.md").write_text("# X\n", encoding="utf-8")
    (kmcp / "notes" / "loose.md").write_text("# Loose\n", encoding="utf-8")
    out = import_notes(make_cfg(), kmcp)
    assert out["copied"] == 3 and len(out["skipped"]) == 2
    assert any("My Notes" in s for s in out["skipped"]) and any("loose.md" in s for s in out["skipped"])


def test_only_a_knowledge_mcp_data_folder_is_accepted(tmp_path, kmcp, make_cfg):
    cfg = make_cfg()
    (tmp_path / "plain").mkdir()
    (tmp_path / "notes-only" / "notes" / "other").mkdir(parents=True)
    (tmp_path / "file.md").write_text("# x\n", encoding="utf-8")
    for path in (tmp_path / "plain", tmp_path / "notes-only", tmp_path / "file.md", tmp_path / "missing",
                 kmcp / "notes"):
        with pytest.raises(ValueError, match="not a knowledge-mcp data folder"):
            import_notes(cfg, path)
    Store(cfg).close()
    with pytest.raises(ValueError, match="already this memory store"):
        import_notes(cfg, cfg.data_dir)
    assert not (cfg.data_dir / "notes").exists()


def test_import_beside_a_running_writer_copies_and_leaves_indexing_to_it(kmcp, make_cfg, store_for):
    cfg = make_cfg()
    writer = store_for(cfg)
    out = import_notes(cfg, kmcp)
    assert out["copied"] == 3 and "error" in out["indexed"]
    writer.refresh(force=True)
    assert writer.counts() == {GLOBAL: 2, PROJECT: 1}


def test_cli_import_reports_counts(kmcp, make_cfg, capsys):
    make_cfg()
    assert cli.main(["memory", "import", str(kmcp)]) == 0
    out = capsys.readouterr().out
    assert "copied        3" in out and "already here  0" in out and "Index: 3 added" in out
    assert cli.main(["memory", "import", str(kmcp)]) == 0
    assert "copied        0" in capsys.readouterr().out


def test_cli_import_refuses_a_wrong_folder(tmp_path, make_cfg, capsys):
    make_cfg()
    assert cli.main(["memory", "import", str(tmp_path)]) == 1
    assert "not a knowledge-mcp data folder" in capsys.readouterr().err


def test_namespaces_no_folder_maps_to_are_named_with_a_hint(kmcp, make_cfg, capsys):
    s = Store(cfgmod.Config(data_dir=kmcp, min_free_gb=0, warn_free_gb=0, refresh_seconds=0))
    try:
        s.write("myapp", "Named project", "wombat", {})
        s.write("path:/home/me/scratch", "Path project", "wombat", {})
    finally:
        s.close()
    out = import_notes(make_cfg(), kmcp)
    assert out["unmatched"] == ["myapp", "path:/home/me/scratch"]  # global and github.com/o/r resolve on their own
    assert import_notes(make_cfg('[memory.projects.myapp]\nmatch = ["github.com/me/myapp"]\n'), kmcp)["unmatched"] == [
        "path:/home/me/scratch"]
    make_cfg()
    assert cli.main(["memory", "import", str(kmcp)]) == 0
    printed = capsys.readouterr().out
    assert "search will not find their notes: myapp, path:/home/me/scratch" in printed
    assert "as [memory.projects.<name>]" in printed


def test_import_counts_a_copy_whose_temp_file_cannot_be_removed(kmcp, make_cfg, monkeypatch):
    real = Path.unlink

    def unlink(self, missing_ok=False):
        if self.name.startswith(".kmcp-"):
            raise PermissionError(13, "in use by another process", str(self))
        return real(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", unlink)
    out = import_notes(make_cfg(), kmcp)
    assert (out["copied"], out["skipped"]) == (3, [])
