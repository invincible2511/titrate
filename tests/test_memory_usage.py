import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

from titrate import cli, doctor, hooks
from titrate.memory import recall, review, usage
from titrate.memory.api import ServerMemory
from titrate.memory.settings import GLOBAL
from titrate.memory.store import Store
from titrate.router import cache_dir

DAY = 86400
OLD = time.time() - 400 * DAY


def snapshot(folder: Path) -> dict:
    return {str(p.relative_to(folder)): (p.stat().st_size, p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else b"")
            for p in sorted(folder.rglob("*"))}


def put(c, name: str, text: str, mtime: float | None = None, ns: str = GLOBAL) -> Path:
    p = c.data_dir / "notes" / ns / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    if mtime:
        os.utime(p, (mtime, mtime))
    return p


def index(c) -> dict[str, str]:
    """title -> id, after indexing every note."""
    s = Store(c)
    try:
        s.refresh(force=True)
        return {t: i for i, t in s.db.execute("SELECT id, title FROM notes")}
    finally:
        s.close()


def measured_since(c, t: float) -> None:
    r = usage.Recorder(c)
    r._conn()   # creates usage.db and its tables
    r.close()
    db = sqlite3.connect(usage.path(c), isolation_level=None)
    db.execute("UPDATE meta SET value = ? WHERE key = 'since'", (t,))
    db.close()


def harvest(c) -> int:
    r = usage.Recorder(c)
    try:
        return r.harvest(cache_dir())
    finally:
        r.close()


def seen(cache: Path, session: str, pointers: dict[str, float], skills: dict | None = None) -> None:
    cache.mkdir(parents=True, exist_ok=True)
    data = {**(skills or {}), **{hooks.MEMORY_SEEN + k: v for k, v in pointers.items()}}
    (cache / f"seen-{session}.json").write_text(json.dumps(data), encoding="utf-8")


def counts(c) -> dict[str, tuple]:
    db = sqlite3.connect(usage.path(c), isolation_level=None)
    try:
        return {r[0]: r[1:] for r in db.execute("SELECT id, pointed, searched, opened FROM usage")}
    finally:
        db.close()


@pytest.fixture
def two(make_cfg):
    """Two notes that match "kafka lag" equally well, both old."""
    c = make_cfg()
    for name in ("a", "b"):
        put(c, f"{name}.md", f"---\ntitle: Kafka lag {name}\n---\nRestart the consumer when kafka lag grows.\n", OLD)
    return c, index(c)


# Usage is counted, privately

def test_search_and_get_are_counted_by_id_never_by_query(two):
    c, ids = two
    mem = ServerMemory(c)
    try:
        found = mem.search("kafka lag secretword")["results"] + mem.search("consumer grows")["results"]
        mem.get(ids["Kafka lag a"])
        with pytest.raises(LookupError):
            mem.get("global:nope/missing.md")
    finally:
        mem.close()
    assert len(found) == 4
    assert counts(c) == {ids["Kafka lag a"]: (0, 2, 1), ids["Kafka lag b"]: (0, 2, 0)}
    raw = b"".join(Path(f"{usage.path(c)}{s}").read_bytes() for s in ("", "-wal") if Path(f"{usage.path(c)}{s}").exists())
    assert b"secretword" not in raw and b"consumer grows" not in raw and b"missing" not in raw


def test_the_server_harvests_recall_pointers_once(two):
    c, ids = two
    a, b = ids["Kafka lag a"], ids["Kafka lag b"]
    now = time.time()
    seen(cache_dir(), "s1", {a: now - 10, b: now - 10}, skills={"some-skill": now})
    seen(cache_dir(), "s2", {a: now - 5, "global:x/ancient.md": now - 200 * DAY})
    mem = ServerMemory(c)
    try:
        mem.harvest()
        mem.harvest()   # the same seen files: counted once
    finally:
        mem.close()
    assert counts(c) == {a: (2, 0, 0), b: (1, 0, 0)}   # never the skill, never a pointer past KEEP_DAYS
    assert harvest(c) == 0


def test_usage_problems_never_fail_a_tool_call(two, capsys):
    c, ids = two
    usage.path(c).mkdir()   # a folder where the database should be
    mem = ServerMemory(c)
    try:
        assert mem.search("kafka lag")["results"]
        assert mem.get(ids["Kafka lag a"])["id"] == ids["Kafka lag a"]
        mem.search("kafka lag")
        mem.harvest()
    finally:
        mem.close()
    err = capsys.readouterr().err
    assert err.count("memory usage count failed") == 1 and "memory usage harvest failed" in err   # logged once
    assert usage.fade_rule(c) is None
    assert cli.main(["memory", "review"]) == 0
    assert "usage data unreadable" in capsys.readouterr().out


def test_a_damaged_usage_file_is_only_a_warning(two, capsys):
    c, _ = two
    usage.path(c).write_bytes(b"not a database" * 100)
    assert usage.fade_rule(c) is None
    assert Store(c, take_lock=False).search("kafka lag", [GLOBAL])
    assert cli.main(["memory", "review", "--json"]) == 0
    assert any("usage data unreadable" in w for w in json.loads(capsys.readouterr().out)["warnings"])


# Fading: bounded, in ranking only

def order(c, query="kafka lag") -> list[str]:
    s = Store(c, take_lock=False)
    try:
        return [h["title"] for h in s.search(query, [GLOBAL])]
    finally:
        s.close()


def test_a_never_opened_old_note_ranks_a_little_lower_and_is_never_dropped(two, make_cfg):
    c, ids = two
    usage.record(c, "opened", [ids["Kafka lag b"]])
    assert order(c) == ["Kafka lag a", "Kafka lag b"]   # measured too briefly: nothing fades yet
    measured_since(c, OLD)
    assert order(c) == ["Kafka lag b", "Kafka lag a"]
    rule = usage.fade_rule(c)
    assert rule(ids["Kafka lag a"], int(OLD * 1e9)) == usage.FADE and rule(ids["Kafka lag b"], int(OLD * 1e9)) == 1.0
    assert rule(ids["Kafka lag a"], time.time_ns()) == 1.0   # a new note is not unused, only new
    assert 0.5 < usage.FADE < 1
    c0 = make_cfg("fade_days = 0\n")
    assert usage.fade_rule(c0) is None and order(c0) == ["Kafka lag a", "Kafka lag b"]


def test_a_strong_match_beats_fading(make_cfg):
    c = make_cfg()
    put(c, "strong.md", "---\ntitle: Kafka lag runbook\ntags: [kafka, lag]\n---\nKafka lag: restart. Kafka lag.\n", OLD)
    put(c, "weak.md", "---\ntitle: Weekly notes\n---\n" + "Many unrelated words here. " * 30 + "kafka lag once\n")
    index(c)
    measured_since(c, OLD)
    assert usage.fade_rule(c)("x", 0) == usage.FADE
    assert order(c) == ["Kafka lag runbook", "Weekly notes"]


def test_recall_fades_too_but_only_among_equal_matches(make_cfg, tmp_path):
    c = make_cfg()
    for name in ("alpha", "beta"):
        put(c, f"{name}.md", f"---\ntitle: Zookeeper quorum {name}\n---\nx\n", OLD)
    put(c, "strong.md", "---\ntitle: Zookeeper quorum timeout\n---\nx\n", OLD)
    for i in range(30):
        put(c, f"bg{i}.md", f"---\ntitle: Background {i}\n---\nnothing\n")
    ids = index(c)
    usage.record(c, "opened", [ids["Zookeeper quorum beta"]])
    settings = {"memory": {"enabled": True, "data_dir": str(c.data_dir)}}

    def titles(prompt):
        return [t for _, t, _ in recall.find(settings, str(tmp_path), prompt, time.monotonic() + 5)]

    assert titles("zookeeper quorum alpha beta")[:2] == ["Zookeeper quorum alpha", "Zookeeper quorum beta"]
    measured_since(c, OLD)
    assert titles("zookeeper quorum alpha beta")[:2] == ["Zookeeper quorum beta", "Zookeeper quorum alpha"]
    assert titles("zookeeper quorum timeout")[0] == "Zookeeper quorum timeout"   # three words beat fading


# The hook stays read only and light

def test_the_hook_reads_usage_without_writing_anything(two, tmp_path, monkeypatch):
    c, _ = two
    monkeypatch.setattr(hooks, "load_index", lambda cache=None, packs=None: None)
    monkeypatch.setattr(hooks, "route", lambda index, prompt: [])
    monkeypatch.setattr(hooks, "RECALL_SECONDS", 5.0)
    for i in range(20):   # so kafka and lag are rare enough for recall
        put(c, f"bg{i}.md", f"---\ntitle: Background {i}\n---\nnothing\n")
    index(c)
    usage.record(c, "searched", ["x"])
    measured_since(c, OLD)
    before = snapshot(c.data_dir)
    out = hooks.claude_code(json.dumps({"prompt": "the kafka lag keeps growing on billing", "session_id": "s",
                                        "cwd": str(tmp_path)}), cache=tmp_path / "c")
    assert "Kafka lag" in out
    assert snapshot(c.data_dir) == before   # no -wal or -shm beside usage.db either


def test_with_memory_off_the_hook_loads_no_memory_code_and_no_sqlite(make_cfg, tmp_path):
    make_cfg(enabled=False)
    event = json.dumps({"prompt": "which kafka clients version should billing use", "session_id": "s",
                        "cwd": str(tmp_path)})
    code = ("import io, sys\nfrom titrate import cli\nsys.stdin = io.StringIO(sys.argv[1])\n"
            "cli.main(['hook', 'claude-code'])\n"
            "print(sorted(m for m in sys.modules if m.startswith('titrate.memory') or m == 'sqlite3'))")
    out = subprocess.run([sys.executable, "-c", code, event], capture_output=True, text=True, check=True).stdout
    assert out.strip().splitlines()[-1] == "[]"


# Review

@pytest.fixture
def crafted(make_cfg):
    c = make_cfg()
    put(c, "noisy.md", "---\ntitle: Grafana dashboard ids\n---\nThe ids.\n", OLD)
    put(c, "unused.md", "---\ntitle: Old printer setup\n---\nDriver notes.\n", OLD)
    put(c, "dup1.md", "---\ntitle: Pin Kafka clients to 3.7\n---\nBilling breaks on newer clients.\n", OLD)
    put(c, "dup2.md", "---\ntitle: Pin Kafka clients to 3.8\n---\nNow 3.8 works for billing.\n")
    put(c, "v1.md", "---\ntitle: Deploy steps v1\n---\nssh and copy\n", OLD)
    put(c, "v2.md", "---\ntitle: Deploy process\nsupersedes: [v1]\n---\nuse the pipeline\n")
    put(c, "v3.md", "---\ntitle: Deploy with argo\nsupersedes: [Deploy process]\n---\nargo sync\n")
    put(c, "fresh.md", "---\ntitle: Laptop backup\n---\nWeekly.\n")
    ids = index(c)
    now = time.time()
    seen(cache_dir(), "s1", {ids["Grafana dashboard ids"]: now - 3 * DAY, ids["Pin Kafka clients to 3.7"]: now - 3 * DAY})
    seen(cache_dir(), "s2", {ids["Grafana dashboard ids"]: now - 2 * DAY})
    seen(cache_dir(), "s3", {ids["Grafana dashboard ids"]: now - DAY})
    usage.record(c, "opened", [ids["Pin Kafka clients to 3.7"], ids["Deploy with argo"]])
    measured_since(c, OLD)
    return c, ids


def run_review(capsys, *args) -> dict:
    assert cli.main(["memory", "review", "--json", *args]) == 0
    return json.loads(capsys.readouterr().out)


def test_review_finds_each_kind(crafted, capsys):
    c, ids = crafted
    before = snapshot(c.data_dir / "notes")
    r = run_review(capsys)
    assert [i["id"] for i in r["recall_noise"]] == [ids["Grafana dashboard ids"]]
    assert r["recall_noise"][0]["pointed"] == 3 and f"supersedes: {ids['Grafana dashboard ids']}" in \
        r["recall_noise"][0]["suggestion"]
    # neither superseded notes nor the noisy one again
    assert {i["title"] for i in r["unused"]} == {"Old printer setup"}
    [pair] = r["similar"]
    assert pair["ids"] == [ids["Pin Kafka clients to 3.7"], ids["Pin Kafka clients to 3.8"]]
    assert f"supersedes: {ids['Pin Kafka clients to 3.7']}" in pair["suggestion"]
    [chain] = r["superseded"]
    assert chain["id"] == ids["Deploy with argo"]
    assert [o["title"] for o in chain["replaces"]] == ["Deploy process", "Deploy steps v1"]
    assert r["warnings"] == [] and r["measured_since"]
    text = (cli.main(["memory", "review"]), capsys.readouterr().out)[1]
    assert "Pointed to often, never opened: 1" in text and "Possible duplicates or contradictions: 1" in text
    assert snapshot(c.data_dir / "notes") == before


def test_review_finds_nothing_in_a_clean_set(make_cfg, capsys):
    c = make_cfg()
    for title, body in (("Postgres vacuum runbook", "Run VACUUM ANALYZE by hand."), ("Release checklist", "Tag it."),
                        ("Windows path quirks", "Long paths need the registry switch.")):
        put(c, f"{title}.md", f"---\ntitle: {title}\n---\n{body}\n")
    index(c)
    measured_since(c, OLD)
    r = run_review(capsys)
    assert r["recall_noise"] == r["unused"] == r["similar"] == r["superseded"] == []
    assert r["ledger"]["pointers"] == 0 and "suggestion" not in r["ledger"]


def test_review_waits_for_enough_measuring_before_calling_notes_unused(crafted, capsys):
    c, _ = crafted
    measured_since(c, time.time() - 10 * DAY)
    r = run_review(capsys)
    assert r["unused"] == [] and "unused notes are listed once it has measured 180 days" in r["warnings"][0]
    assert run_review(capsys, "--days", "5")["unused"]


def test_review_days_must_be_positive(make_cfg, capsys):
    make_cfg()
    with pytest.raises(SystemExit):
        cli.main(["memory", "review", "--days", "0"])
    assert "1 or more" in capsys.readouterr().err


def test_a_bad_fade_days_is_reported(make_cfg):
    assert make_cfg().fade_days == 180
    with pytest.raises(ValueError, match="memory.fade_days must be 0 or more"):
        make_cfg("fade_days = -1\n")


# The ledger

def test_ledger_counts_pointers_tokens_and_opens(crafted, capsys):
    c, ids = crafted
    g, k = ids["Grafana dashboard ids"], ids["Pin Kafka clients to 3.7"]
    now = time.time()
    snap = review.Snapshot(since=OLD, notes={k: {"last_opened": now - DAY}},
                          pointers={(g, now - 3 * DAY), (k, now - 3 * DAY), (g, now - 2 * DAY), (g, now - 40 * DAY)})
    led = review.ledger(c, snap, now)
    assert review.SAMPLE == doctor.MEMORY_SAMPLE[1:]
    per = {nid: doctor.tokens(hooks.memory_line(nid, *doctor.MEMORY_SAMPLE[1:])) for nid in (g, k)}
    assert led == {"days": 30, "pointers": 3, "prompts": 2, "opened": 1,
                   "tokens": 2 * per[g] + per[k] + 2 * doctor.tokens(hooks.MEMORY_NOTICE)}
    r = run_review(capsys)["ledger"]   # from the crafted seen files and usage.db
    assert (r["pointers"], r["prompts"], r["opened"]) == (4, 3, 1)


def test_ledger_suggests_turning_recall_off_when_it_does_not_pay(make_cfg, tmp_path, monkeypatch, capsys):
    c = make_cfg()
    now = time.time()
    seen(cache_dir(), "many", {f"global:x/n{i}.md": now - i * 60 for i in range(25)})
    monkeypatch.setattr(doctor, "mcp_tokens", lambda memory=False, ladder=False: None)
    line = doctor.render_memory(doctor.report(home=tmp_path)["memory"])
    assert "recall in the last 30 days: 25 pointers" in line and "0 later opened" in line
    assert "titrate memory recall off" in line
    usage.record(c, "opened", [f"global:x/n{i}.md" for i in range(5)], now=now)
    assert "recall off" not in doctor.render_memory(doctor.report(home=tmp_path)["memory"])
    assert "suggestion" not in run_review(capsys)["ledger"]


# Nothing in the notes folder ever changes

def test_nothing_here_touches_a_note(crafted, tmp_path, monkeypatch, capsys):
    c, ids = crafted
    monkeypatch.setattr(doctor, "mcp_tokens", lambda memory=False, ladder=False: None)
    notes = c.data_dir / "notes"
    before = snapshot(notes)
    mem = ServerMemory(c)
    try:
        mem.search("kafka clients")
        mem.get(ids["Old printer setup"])
        mem.harvest()
    finally:
        mem.close()
    hooks.claude_code(json.dumps({"prompt": "grafana dashboard ids for billing", "session_id": "z",
                                  "cwd": str(tmp_path)}), cache=cache_dir())
    harvest(c)
    assert cli.main(["memory", "review"]) == 0 and cli.main(["memory", "review", "--json"]) == 0
    doctor.report(home=tmp_path)
    capsys.readouterr()
    assert snapshot(notes) == before


# Review findings: each has a regression test

def test_the_hook_with_recall_on_loads_nothing_heavy(two, tmp_path, make_cfg):
    """Only what recall itself needs comes on top of a prompt with memory off; dataclasses alone took ~40 ms."""
    c, _ = two
    measured_since(c, OLD)   # usage.db exists, so the hook really reads it
    event = json.dumps({"prompt": "the kafka lag keeps growing on billing", "session_id": "s", "cwd": str(tmp_path)})
    code = ("import io, sys\nfrom titrate import cli\nsys.stdin = io.StringIO(sys.argv[1])\n"
            "cli.main(['hook', 'claude-code'])\nprint(' '.join(sorted(sys.modules)))")

    def modules() -> set[str]:
        out = subprocess.run([sys.executable, "-c", code, event], capture_output=True, text=True, check=True).stdout
        return set(out.strip().splitlines()[-1].split())

    on = modules()
    make_cfg(enabled=False)
    added = on - modules()
    assert "titrate.memory.usage" in added and "dataclasses" not in on
    assert not added & {"inspect", "ast", "dis", "titrate.memory.review", "titrate.memory.store", "titrate.memory.api"}


def test_duplicate_detection_stays_quick_on_thousands_of_notes(make_cfg):
    import random

    rng = random.Random(7)
    vocab = [f"w{i:05d}x" for i in range(20000)]
    notes = [{"id": f"global:k/n{i}.md", "ns": GLOBAL, "stem": f"n{i}", "title": " ".join(rng.sample(vocab, 4)),
              "description": None, "tags": "", "supersedes": "", "mtime_ns": 0,
              "body": " ".join(rng.choices(vocab[:3000], k=60) + rng.sample(vocab, 30))} for i in range(5000)]
    notes[1]["body"], notes[1]["title"] = notes[0]["body"], notes[0]["title"]   # one real duplicate
    started = time.perf_counter()
    found = review._similar(notes)
    took = time.perf_counter() - started
    assert [p["ids"] for p in found] == [["global:k/n0.md", "global:k/n1.md"]]
    assert took < 10, took   # about a second on a laptop; generous for slow CI runners


def test_daily_logs_are_not_duplicates_by_date(make_cfg):
    notes = [{"id": f"global:k/s{d}.md", "ns": GLOBAL, "stem": f"s{d}", "title": f"Standup 2026-03-{d:02d}",
              "description": None, "tags": "", "supersedes": "", "mtime_ns": d,
              "body": f"Yesterday: item {d}. Today: item {d + 1}. Blockers: none."} for d in range(1, 29)]
    assert review._similar(notes) == []


def test_a_reader_drops_a_read_a_writer_tore(two):
    c, _ = two
    measured_since(c, OLD)
    assert not Path(f"{usage.path(c)}-wal").exists()

    def work(db):
        rec = usage.Recorder(c)   # a writer opens while the file is read as immutable
        rec.record("opened", ["x"])
        db.execute("SELECT count(*) FROM usage").fetchone()
        rec.close()
        return "torn?"

    with pytest.raises(usage.Changed):
        usage.read(usage.path(c), work)


def test_the_server_keeps_one_connection_so_readers_use_wal_locking(two):
    c, ids = two
    measured_since(c, OLD)
    mem = ServerMemory(c)
    try:
        mem.get(ids["Kafka lag b"])
        assert Path(f"{usage.path(c)}-wal").exists()   # stays while the server runs
        rule = usage.fade_rule(c)   # read with normal locking beside the open writer
        assert rule(ids["Kafka lag a"], 0) == usage.FADE and rule(ids["Kafka lag b"], 0) == 1.0
        started = time.perf_counter()
        for _ in range(20):
            mem.get(ids["Kafka lag a"])
        assert counts(c)[ids["Kafka lag a"]][2] == 20
    finally:
        mem.close()
    assert (time.perf_counter() - started) / 20 < 0.5


def test_a_busy_usage_db_costs_a_count_not_seconds_and_logs_nothing(two, capsys):
    c, ids = two
    measured_since(c, OLD)
    mem = ServerMemory(c)
    try:
        mem.search("kafka lag")   # the server's connection is open
        holder = sqlite3.connect(usage.path(c), isolation_level=None)
        holder.execute("BEGIN IMMEDIATE")
        started = time.perf_counter()
        assert mem.search("kafka lag")["results"] and mem.get(ids["Kafka lag a"])["id"]
        took = time.perf_counter() - started
        holder.execute("ROLLBACK")
        holder.close()
        mem.search("kafka lag")
    finally:
        mem.close()
    assert took < 1.5, took
    assert capsys.readouterr().err == ""   # neither "failed" nor "works again"
    assert counts(c)[ids["Kafka lag a"]][1] == 2   # the busy search was lost, nothing else


def test_read_get_counts_as_an_open(two, capsys):
    c, ids = two
    assert cli.main(["memory", "read", "get", "--id", ids["Kafka lag a"]]) == 0
    assert json.loads(capsys.readouterr().out)["ok"]
    assert counts(c)[ids["Kafka lag a"]] == (0, 0, 1)


def test_a_supersedes_from_another_project_does_not_hide_a_note_everywhere(make_cfg, capsys):
    c = make_cfg()
    put(c, "base.md", "---\ntitle: Shared lint rules\n---\nUse ruff.\n", OLD)
    ids = index(c)
    base = ids["Shared lint rules"]
    put(c, "mine.md", f"---\ntitle: App lint rules\nsupersedes: [{base}]\n---\nUse ruff and mypy.\n", ns="myapp")
    put(c, "old.md", "---\ntitle: Old app rule\n---\nx\n", OLD, ns="myapp")
    put(c, "new.md", "---\ntitle: New global rule\nsupersedes: [Old app rule]\n---\ny\n")   # a name: same namespace only
    index(c)
    measured_since(c, OLD)
    r = run_review(capsys)
    assert "Shared lint rules" in {i["title"] for i in r["unused"]}   # still shown outside myapp
    [chain] = [ch for ch in r["superseded"] if ch["title"] == "App lint rules"]
    assert chain["replaces"] == [{"id": base, "namespace": GLOBAL, "title": "Shared lint rules",
                                  "superseded_from": "myapp"}]
    assert "Old app rule" in {i["title"] for i in r["unused"]}   # a global note cannot supersede it by name
    assert cli.main(["memory", "review"]) == 0
    assert "(superseded from myapp, so hidden only where its notes show)" in capsys.readouterr().out


def test_the_text_report_is_capped_and_json_is_complete(make_cfg, capsys):
    c = make_cfg()
    for i in range(30):
        put(c, f"n{i}.md", f"---\ntitle: Topic {i} alone\n---\nbody{i}\n", OLD)
    index(c)
    measured_since(c, OLD)
    assert len(run_review(capsys)["unused"]) == 30
    assert cli.main(["memory", "review"]) == 0
    text = capsys.readouterr().out
    assert "Not opened in 180 days: 30" in text and "and 10 more (titrate memory review --json lists all)" in text
    assert text.count("Not opened in 180 days. Keep it") == review.TEXT_LIMIT
