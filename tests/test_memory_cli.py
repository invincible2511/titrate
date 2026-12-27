import json
import re
from pathlib import Path

from second_brain import commands as memory_cli
from second_brain.settings import GLOBAL

from titrate import cli
from titrate.config import settings_path

ISO_UTC = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00$")


def read(capsys, *args):
    code = cli.main(["memory", "read", *args])
    out = capsys.readouterr().out
    assert out.count("\n") == 1  # one JSON object and nothing else on stdout
    return code, json.loads(out)


def seed(make_cfg, store_for, entries):
    cfg = make_cfg()
    s = store_for(cfg)
    ids = [s.write(GLOBAL, title, body, meta)["id"] for title, body, meta in entries]
    s.close()
    return cfg, ids


def test_read_meta_and_list(tmp_path, make_cfg, store_for, capsys):
    seed(make_cfg, store_for, [("Alpha", "quokka alpha", {"type": "decision"}), ("Beta", "quokka beta", {})])

    code, out = read(capsys, "meta")
    assert code == 0 and out == {"ok": True, "namespaces": {GLOBAL: 2}, "types": {"decision": 1, "": 1}, "total": 2}

    code, out = read(capsys, "list", "--limit", "1")
    assert code == 0 and out["ok"] is True and len(out["items"]) == 1 and out["has_more"] is True
    assert set(out["items"][0]) == {"id", "namespace", "title", "type", "date", "modified"}
    assert ISO_UTC.match(out["items"][0]["modified"])
    code, out = read(capsys, "list", "--ns", GLOBAL, "--type", "decision")
    assert code == 0 and [i["title"] for i in out["items"]] == ["Alpha"]
    code, out = read(capsys, "list", "--ns", "absent", "--offset", "5")
    assert code == 0 and out == {"ok": True, "items": [], "has_more": False, "limit": 50}
    assert read(capsys, "list", "--limit", "-1") == (1, {"ok": False, "error": "limit and offset must be non-negative"})


def test_read_search(tmp_path, make_cfg, store_for, capsys):
    seed(make_cfg, store_for, [("Alpha", "quokka alpha", {"type": "decision"}), ("Beta", "quokka beta", {})])

    code, out = read(capsys, "search", "--q", "quokka")
    assert code == 0 and out["ok"] is True
    assert {h["title"] for h in out["items"]} == {"Alpha", "Beta"}
    assert all(h["snippet"] for h in out["items"])
    assert all(ISO_UTC.match(h["modified"]) for h in out["items"])

    code, out = read(capsys, "search", "--q", "quokka", "--type", "decision")
    assert code == 0 and [h["title"] for h in out["items"]] == ["Alpha"]
    code, out = read(capsys, "search", "--q", "quokka", "--type", "")
    assert code == 0 and [h["title"] for h in out["items"]] == ["Beta"]
    for q in ("a", " x ", "   "):
        assert read(capsys, "search", "--q", q) == (1, {"ok": False, "error": "query too short"})


def test_read_get_found_not_found_and_truncation(tmp_path, make_cfg, store_for, capsys):
    _, ids = seed(make_cfg, store_for, [("Small", "quoll small", {}), ("Big", "z" * 1_000_001, {})])

    code, out = read(capsys, "get", "--id", ids[0])
    assert code == 0 and out["truncated"] is False and out["note"]["title"] == "Small"
    assert "quoll small" in out["note"]["text"]
    code, out = read(capsys, "get", "--id", "global:missing")
    assert code == 1 and out["ok"] is False and "not found" in out["error"]
    code, out = read(capsys, "get", "--id", ids[1])
    assert code == 0 and out["truncated"] is True and len(out["note"]["text"]) == 1_000_000


def test_read_works_beside_a_running_writer(tmp_path, make_cfg, store_for, capsys):
    cfg = make_cfg()
    writer = store_for(cfg)
    writer.write(GLOBAL, "Live", "quoll live words", {"type": "decision"})
    assert writer.locked

    assert read(capsys, "meta")[0] == 0
    code, out = read(capsys, "list", "--ns", GLOBAL)
    assert code == 0 and [i["title"] for i in out["items"]] == ["Live"]
    assert writer.search("quoll", [GLOBAL])


def test_read_builds_a_missing_index_and_reports_bad_settings(tmp_path, make_cfg, capsys):
    cfg = make_cfg()
    code, out = read(capsys, "meta")
    assert code == 0 and out["total"] == 0 and cfg.db_path.exists()
    settings_path().write_text("[memory]\nenabled = true\nmin_free_gb = 'x'\n", encoding="utf-8")
    code, out = read(capsys, "meta")
    assert code == 1 and out["ok"] is False and "bad settings" in out["error"]


def test_read_bad_limit_is_a_json_error(tmp_path, capsys):
    code, out = read(capsys, "list", "--limit", "abc")
    assert code == 1 and out["ok"] is False and "bad arguments" in out["error"]


def test_read_missing_q_is_a_json_error(tmp_path, capsys):
    code, out = read(capsys, "search")
    assert code == 1 and out["ok"] is False and "bad arguments" in out["error"]


def test_read_unknown_op_is_a_json_error(tmp_path, capsys):
    code, out = read(capsys, "bogus")
    assert code == 1 and out["ok"] is False and "bad arguments" in out["error"]


def test_read_ns_value_starting_with_a_dash(tmp_path, make_cfg, store_for, capsys):
    seed(make_cfg, store_for, [("Alpha", "quokka alpha", {})])
    code, out = read(capsys, "list", "--ns=-x")
    assert code == 0 and out["ok"] is True and out["items"] == []
    code, out = read(capsys, "list", "--ns", "-x")
    assert code == 1 and out["ok"] is False and "bad arguments" in out["error"]


def test_read_list_untyped_type_matches_meta_key(tmp_path, make_cfg, store_for, capsys):
    seed(make_cfg, store_for, [("Typed", "quokka typed", {"type": "decision"}), ("Bare", "quokka bare", {})])
    code, out = read(capsys, "meta")
    assert code == 0 and out["types"] == {"decision": 1, "": 1}
    code, out = read(capsys, "list", "--type", "")
    assert code == 0 and [i["title"] for i in out["items"]] == ["Bare"]
    assert all(i["type"] == "" for i in out["items"])
    assert len(read(capsys, "list")[1]["items"]) == 2


def test_read_echoes_clamped_limits(tmp_path, make_cfg, store_for, capsys):
    seed(make_cfg, store_for, [("Alpha", "quokka alpha", {})])
    code, out = read(capsys, "list", "--limit", "500")
    assert code == 0 and out["limit"] == 200
    code, out = read(capsys, "search", "--q", "quokka", "--limit", "0")
    assert code == 0 and out["limit"] == 1 and len(out["items"]) == 1


def test_read_exists_error_is_a_json_error(tmp_path, make_cfg, monkeypatch, capsys):
    cfg = make_cfg()
    real_exists = Path.exists

    def denied(p):
        if p == cfg.db_path:
            raise PermissionError("stat denied")
        return real_exists(p)

    monkeypatch.setattr(Path, "exists", denied)
    code, out = read(capsys, "meta")
    assert code == 1 and out["ok"] is False and "denied" in out["error"]


def test_read_print_error_is_a_json_error(tmp_path, make_cfg, monkeypatch, capsys):
    make_cfg()
    calls, real = [], print

    def once(*args, **kwargs):
        calls.append(args)
        if len(calls) == 1:
            raise OSError("stdout closed")
        return real(*args, **kwargs)

    monkeypatch.setattr(memory_cli, "print", once, raising=False)
    code, out = read(capsys, "meta")
    assert code == 1 and out["ok"] is False and "stdout closed" in out["error"]


def test_read_get_has_modified_but_store_defaults_do_not(tmp_path, make_cfg, store_for, capsys):
    cfg, ids = seed(make_cfg, store_for, [("Alpha", "quokka alpha", {})])
    code, out = read(capsys, "get", "--id", ids[0])
    assert code == 0 and ISO_UTC.match(out["note"]["modified"])
    s = store_for(cfg)
    try:  # the memory tools share search/get/recent; their payloads stay as they were
        assert "modified" not in s.get(ids[0], [GLOBAL])
        assert all("modified" not in h for h in s.search("quokka", [GLOBAL]))
        assert all("modified" not in h for h in s.recent([GLOBAL]))
    finally:
        s.close()


def test_read_sees_notes_written_by_hand(make_cfg, store_for, capsys):
    cfg, _ = seed(make_cfg, store_for, [("Alpha", "quokka alpha", {})])
    (cfg.write_dir(GLOBAL) / "by-hand.md").write_text("# By hand\nquokka typed in an editor\n", encoding="utf-8")
    code, out = read(capsys, "search", "--q", "quokka")
    assert code == 0 and {h["title"] for h in out["items"]} == {"Alpha", "By hand"}
    assert read(capsys, "meta")[1]["total"] == 2
