import json
import os
import subprocess
import sys
import tomllib

import pytest
from second_brain import settings
from second_brain.settings import GLOBAL, Exclude
from second_brain.store import Store

from titrate import cli, config, doctor


def saved() -> dict:
    return tomllib.loads(config.settings_path().read_text(encoding="utf-8"))


def test_flat_settings_render_exactly_as_before():
    text = config.render_settings({"packs": ["teacher"], "hook": True, "mcp": False})
    assert text == ('# Titrate settings. Read by the recall hook and the MCP server.\n\n'
                    'packs = ["teacher"]\nhook = true\nmcp = false\n')


def test_memory_tables_round_trip_and_leave_other_settings_alone():
    data = {
        "packs": ["software-developer"], "hook": True,
        "memory": {
            "enabled": True, "data_dir": "C:\\Users\\me\\notes \"x\"", "backup_dir": "/mnt/backup",
            "disk_paths": ["/", "/mnt/c"], "min_free_gb": 2.5, "snapshot_keep_days": 7,
            "projects": {
                "global": {"sources": [], "write_dir": "~/notes"},
                "github.com/o/r": {"match": ["github.com/o/r", "path:~/code/r"], "exclude": ["**/drafts/**"]},
                "empty": {},
            },
        },
        "mcp": False,
    }
    text = config.render_settings(data)
    assert text.startswith('# Titrate settings. Read by the recall hook and the MCP server.\n\n'
                           'packs = ["software-developer"]\nhook = true\nmcp = false\n\n[memory]\n')
    assert '[memory.projects."github.com/o/r"]' in text and "[memory.projects.empty]" in text
    assert tomllib.loads(text) == data
    config.save_settings(data)
    assert config.load_settings() == data
    cfg = settings.load()
    assert cfg.enabled and cfg.min_free_gb == 2.5 and cfg.snapshot_keep_days == 7
    assert set(cfg.projects) == {"global", "github.com/o/r", "empty"}
    assert cfg.projects["github.com/o/r"].exclude.patterns == ["**/drafts/**"]


def test_install_keeps_the_memory_settings(tmp_path):
    from titrate import install

    config.save_settings({"memory": {"enabled": True, "projects": {"global": {"sources": []}}}})
    install.install(tmp_path, "titrate", hook=False, mcp=False, packs=["teacher"])
    assert config.load_settings() == {"memory": {"enabled": True, "projects": {"global": {"sources": []}}},
                                      "packs": ["teacher"]}


def test_memory_is_off_by_default_and_lives_beside_the_settings():
    cfg = settings.load()
    assert cfg.enabled is False and cfg.backup_dir is None and cfg.projects == {}
    assert cfg.data_dir == (config.config_dir() / "memory").resolve()
    assert not config.settings_path().exists() and not cfg.data_dir.exists()


@pytest.mark.parametrize("value, says", [
    ({"enabled": "yes"}, "memory.enabled"),
    ({"data_dir": 5}, "memory.data_dir"),
    ({"disk_paths": "/"}, "memory.disk_paths"),
    ({"min_free_gb": True}, "memory.min_free_gb"),
    ({"projects": {"p": {"sources": "~/notes"}}}, "memory.projects.p.sources"),
    ({"projects": {"p": {"write_dir": ["x"]}}}, "memory.projects.p.write_dir"),
    ({"projects": {"p": 1}}, "memory.projects"),
])
def test_wrong_value_types_are_named(value, says):
    with pytest.raises(ValueError, match=says.replace(".", r"\.")):
        settings.load({"memory": value})


@pytest.mark.parametrize("args", [["check"], ["rebuild"], ["backup"], ["drill"], ["import", "."]])
def test_commands_say_how_to_turn_memory_on(capsys, args):
    assert cli.main(["memory", *args]) == 1
    assert "titrate memory on" in capsys.readouterr().err
    assert not settings.load().data_dir.exists()


def test_read_says_how_to_turn_memory_on(capsys):
    assert cli.main(["memory", "read", "meta"]) == 1
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is False and "titrate memory on" in out["error"]


def test_where_works_while_memory_is_off(tmp_path, capsys):
    assert cli.main(["memory", "where", str(tmp_path)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["namespace"] == out["key"] == f"path:{tmp_path.resolve()}"
    assert out["visible"] == [out["namespace"], GLOBAL]


def test_on_and_off_keep_the_other_settings_and_the_notes(tmp_path, capsys):
    config.save_settings({"packs": ["teacher"], "hook": True})
    assert cli.main(["memory", "on"]) == 0
    out = capsys.readouterr().out
    assert "Memory is on: 0 notes in" in out and "nothing is sent anywhere" in out
    assert saved() == {"packs": ["teacher"], "hook": True, "memory": {"enabled": True}}
    cfg = settings.load()
    assert cfg.db_path.exists()
    s = Store(cfg)
    s.write(GLOBAL, "Kept", "wombat", {})
    s.close()
    assert cli.main(["memory", "off"]) == 0
    assert "Your notes stay in" in capsys.readouterr().out
    assert saved() == {"packs": ["teacher"], "hook": True, "memory": {"enabled": False}}
    assert list((cfg.data_dir / "notes" / GLOBAL).glob("*.md"))
    assert cli.main(["memory", "on"]) == 0
    assert "1 notes" in capsys.readouterr().out


def test_off_without_a_memory_table_writes_nothing(capsys):
    assert cli.main(["memory", "off"]) == 0
    assert "already off" in capsys.readouterr().out
    assert not config.settings_path().exists()


@pytest.mark.parametrize("text", ["memory = 5\n", "packs = [unclosed\n", "[memory]\nmin_free_gb = 'x'\n"])
def test_on_refuses_bad_settings_and_changes_nothing(capsys, text):
    config.settings_path().parent.mkdir(parents=True)
    config.settings_path().write_text(text, encoding="utf-8")
    assert cli.main(["memory", "on"]) == 2
    assert "bad memory settings" in capsys.readouterr().err
    assert config.settings_path().read_text(encoding="utf-8") == text


def test_check_rebuild_backup_and_drill(make_cfg, capsys):
    cfg = make_cfg()
    s = Store(cfg)
    s.write(GLOBAL, "One", "wombat", {})
    s.close()
    assert cli.main(["memory", "check"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["counts"] == {GLOBAL: 1} and out["read_only"] is False
    assert cli.main(["memory", "rebuild"]) == 0
    assert json.loads(capsys.readouterr().out)["added"] == 1
    assert cli.main(["memory", "backup"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True
    assert cli.main(["memory", "drill"]) == 0
    assert json.loads(capsys.readouterr().out)["checked"] == 1


def test_rebuild_refuses_while_another_process_holds_the_store(make_cfg, store_for, capsys):
    writer = store_for(make_cfg())
    assert cli.main(["memory", "rebuild"]) == 1
    assert "holds" in capsys.readouterr().err
    assert cli.main(["memory", "check"]) == 0  # check reads beside it
    assert json.loads(capsys.readouterr().out)["read_only"] is True
    assert writer.locked


def test_backup_without_a_backup_dir_says_so(make_cfg, capsys):
    make_cfg(backup=False)
    assert cli.main(["memory", "backup"]) == 1
    assert "backup_dir is not configured" in capsys.readouterr().err


@pytest.mark.skipif(os.name != "nt", reason="Windows paths")
def test_windows_absolute_globs_match_either_separator_and_any_case():
    ex = Exclude(["C:\\Notes\\drafts\\", "D:/Archive/**"])
    assert ex.patterns == ["C:/Notes/drafts/**", "D:/Archive/**"]
    assert ex.match(None, "c:\\notes\\Drafts\\a.md") and ex.match_dir(None, "C:\\Notes\\drafts")
    assert ex.match("x.md", "D:\\archive\\x.md") and not ex.match("a.md", "C:\\Notes\\a.md")


def test_doctor_says_memory_is_off():
    m = doctor.memory_report()
    assert m["enabled"] is False
    assert doctor.render_memory(m) == "Memory: off (turn it on with: titrate memory on)"


def test_doctor_shows_notes_folder_and_index_health(make_cfg):
    cfg = make_cfg()
    assert "no notes yet" in doctor.render_memory(doctor.memory_report())
    assert not cfg.data_dir.exists()  # doctor only reads
    s = Store(cfg)
    s.write(GLOBAL, "One", "wombat", {})
    s.write(GLOBAL, "Two", "wombat", {})
    s.close()
    line = doctor.render_memory(doctor.memory_report())
    assert line.startswith("Memory: on, 2 notes in ") and line.endswith(", index ok, recall on")
    cfg.db_path.write_bytes(b"not a database" * 100)
    for suffix in ("-wal", "-shm"):
        (cfg.data_dir / f"index.db{suffix}").unlink(missing_ok=True)
    assert "rebuilt from the notes" in doctor.render_memory(doctor.memory_report())
    assert cfg.db_path.read_bytes() == b"not a database" * 100


def test_doctor_reports_bad_memory_settings_without_failing(tmp_path, monkeypatch):
    config.save_settings({"memory": {"enabled": "yes"}})
    assert "settings not readable" in doctor.render_memory(doctor.memory_report())
    monkeypatch.setattr(doctor, "mcp_tokens", lambda **_: None)
    data = doctor.report(home=tmp_path)
    assert "memory.enabled" in data["memory"]["error"]
    assert "Memory: settings not readable" in doctor.render(data)


@pytest.mark.parametrize("extra, enabled", [("", False), ("recall = false\n", True)])
def test_the_hook_never_loads_memory_or_sqlite_when_memory_or_recall_is_off(make_cfg, extra, enabled):
    make_cfg(extra, enabled=enabled)
    event = json.dumps({"prompt": "write unit tests for my parser", "session_id": "s", "cwd": os.getcwd()})
    code = ("import io, sys\nfrom titrate import cli\nsys.stdin = io.StringIO(sys.argv[1])\n"
            "cli.main(['hook', 'claude-code'])\n"
            "print(sorted(m for m in sys.modules if m in ('second_brain.store', 'second_brain.recall', 'second_brain.settings', 'sqlite3', 'importlib.metadata')))")
    out = subprocess.run([sys.executable, "-c", code, event], capture_output=True, text=True, check=True).stdout
    assert out.strip().splitlines()[-1] == "[]"


def write_settings(text: str) -> None:
    config.settings_path().parent.mkdir(parents=True, exist_ok=True)
    config.settings_path().write_bytes(text.encode("utf-8"))


def raw() -> str:
    return config.settings_path().read_bytes().decode("utf-8")


MINE = ('# my notes about this file\r\npacks = ["teacher"]  # keep these\r\n\r\n[memory]  # mine\r\n'
        '  enabled = false   # for now\r\ndata_dir = "~/notes"\r\n\r\n[memory.projects."github.com/o/r"]\r\n'
        'exclude = ["**/drafts/**"]\r\n')


def test_on_and_off_change_only_the_enabled_line(capsys, tmp_path):
    write_settings(MINE.replace('"~/notes"', f"'{tmp_path / 'notes'}'"))
    before = raw()
    assert cli.main(["memory", "on"]) == 0
    assert raw() == before.replace("enabled = false   # for now", "enabled = true   # for now")
    assert cli.main(["memory", "off"]) == 0
    assert raw() == before


def test_on_adds_a_memory_table_and_keeps_everything_else(capsys):
    write_settings('# mine\npacks = ["teacher"]  # keep')
    assert cli.main(["memory", "on"]) == 0
    assert raw() == '# mine\npacks = ["teacher"]  # keep\n\n[memory]\nenabled = true\n'


def test_on_puts_enabled_into_a_memory_table_that_lacks_it(capsys, tmp_path):
    write_settings(f"[memory]\ndata_dir = '{tmp_path / 'n'}'\n[memory.projects.a]\nsources = []\n")
    assert cli.main(["memory", "on"]) == 0
    assert raw() == f"[memory]\nenabled = true\ndata_dir = '{tmp_path / 'n'}'\n[memory.projects.a]\nsources = []\n"


def test_asking_for_the_current_value_writes_nothing(capsys):
    write_settings("[memory]\nenabled = true # already\n")
    os.utime(config.settings_path(), (1_000_000_000, 1_000_000_000))
    assert cli.main(["memory", "on"]) == 0
    assert config.settings_path().stat().st_mtime == 1_000_000_000
    write_settings("# no memory table\n")
    assert cli.main(["memory", "off"]) == 0
    assert raw() == "# no memory table\n"


@pytest.mark.parametrize("text", ["memory.data_dir = '/x'\n", "memory = { data_dir = '/x' }\n",
                                  "note = '''\n[memory]\nenabled = false\n'''\n"])
def test_settings_it_cannot_edit_in_place_are_left_for_the_user(capsys, text):
    write_settings(text)
    assert cli.main(["memory", "on"]) == 2
    assert "edit it by hand" in capsys.readouterr().err
    assert raw() == text


def test_off_works_even_when_other_memory_settings_are_wrong(capsys):
    write_settings("[memory]\nenabled = true\nmin_free_gb = 'lots'\n")
    assert cli.main(["memory", "off"]) == 0
    assert raw() == "[memory]\nenabled = false\nmin_free_gb = 'lots'\n"
    assert "Memory is off" in capsys.readouterr().out


@pytest.mark.skipif(os.name != "nt", reason="Windows network paths")
def test_windows_network_path_globs_keep_their_leading_double_slash():
    ex = Exclude([r"\\nas\share\notes\drafts" + "\\", "//nas/share//old/**"])
    assert ex.patterns == ["//nas/share/notes/drafts/**", "//nas/share/old/**"]
    assert ex.match(None, r"\\nas\share\notes\drafts\a.md") and ex.match(None, r"\\NAS\share\old\b.md")
    assert not ex.match(None, r"\\nas\share\notes\a.md")
