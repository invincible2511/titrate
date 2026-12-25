"""The model ladder sends one chore to the configured OpenAI-compatible endpoint, only when one is configured."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from titrate import ladder


@pytest.fixture
def server():
    """A local stand-in for an OpenAI-compatible API; records what it was sent and answers as told."""
    seen, reply = [], {"status": 200, "body": None, "location": None}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append({"path": self.path, "headers": dict(self.headers),
                         "body": json.loads(self.rfile.read(int(self.headers["Content-Length"])))})
            self.send_response(reply["status"])
            if reply["location"]:
                self.send_header("Location", reply["location"])
            self.end_headers()
            body = reply["body"] if reply["body"] is not None else {
                "choices": [{"message": {"content": "  three bullet points  "}}],
                "usage": {"prompt_tokens": 120, "completion_tokens": 30}}
            self.wfile.write(body if isinstance(body, bytes) else json.dumps(body).encode())

        def log_message(self, *args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield {"url": f"http://127.0.0.1:{httpd.server_port}/v1", "seen": seen, "reply": reply}
    httpd.shutdown()


@pytest.fixture(autouse=True)
def cache(tmp_path, monkeypatch):
    monkeypatch.setattr(ladder, "ledger_path", lambda: tmp_path / "ladder.json")


def test_a_chore_goes_to_the_model_and_is_counted(server, monkeypatch):
    monkeypatch.setenv("MY_KEY", "sk-test")
    settings = {"ladder": {"base_url": server["url"] + "/", "model": "small", "api_key_env": "MY_KEY"}}
    result = ladder.chore("Summarise in three bullets", "Some long text.", settings)
    assert result == {"answer": "three bullet points", "model": "small", "prompt_tokens": 120, "completion_tokens": 30}
    sent = server["seen"][0]
    assert sent["path"] == "/v1/chat/completions" and sent["headers"]["Authorization"] == "Bearer sk-test"
    assert sent["body"]["model"] == "small" and sent["body"]["messages"][0]["role"] == "system"
    assert sent["body"]["messages"][1]["content"] == "Summarise in three bullets\n\n---\nSome long text."
    ladder.chore("Again", settings=settings)
    assert ladder.ledger() | {"since": "-"} == {"since": "-", "chores": 2, "prompt_tokens": 240, "completion_tokens": 60,
                                                 "file_chars": 0}


def test_the_model_reads_files_so_the_main_one_does_not_have_to(server, tmp_path):
    log = tmp_path / "build.log"
    log.write_text("step 1 ok\nstep 2 FAILED: disk full\n", encoding="utf-8")
    settings = {"ladder": {"base_url": server["url"], "model": "small"}}
    ladder.chore("Which step failed, and why?", settings=settings, files=[str(log)])
    sent = server["seen"][0]["body"]["messages"][1]["content"]
    assert sent.startswith("Which step failed, and why?\n\n---\n=== ") and "step 2 FAILED: disk full" in sent
    assert ladder.ledger()["file_chars"] == len(log.read_text(encoding="utf-8"))
    (tmp_path / "image.bin").write_bytes(bytes([0xFF, 0xFE, 0x00, 0x81]))
    for name, message in [(str(tmp_path / "missing.txt"), "is not a file"), (str(tmp_path), "is not a file"),
                          (str(tmp_path / "image.bin"), "not a text file")]:
        with pytest.raises(ladder.LadderError, match=message):
            ladder.chore("x", settings=settings, files=[name])
    assert len(server["seen"]) == 1


@pytest.mark.parametrize("table, problem", [
    ({"base_url": "http://example.com/v1", "model": "m"}, "must use https"),
    ({"base_url": "ftp://localhost/v1", "model": "m"}, "must start with https://"),
    ({"base_url": "https://example.com/v1"}, "needs base_url and model"),
    ({"base_url": "https://example.com/v1", "model": "m", "api_key_env": "sk-abc123!"}, "name of an environment variable"),
    ({"base_url": "https://example.com/v1", "model": "m", "api_key_env": "UNSET_FOR_TITRATE_TEST"}, "is not set"),
    ("on", "must be a table"),
])
def test_settings_that_could_leak_or_cannot_work_are_refused(table, problem):
    cfg, found = ladder.config({"ladder": table})
    assert cfg is None and problem in found
    with pytest.raises(ladder.LadderError, match=problem):
        ladder.chore("x", settings={"ladder": table})


def test_off_until_configured_and_nothing_is_sent():
    assert ladder.config({}) == (None, "")
    with pytest.raises(ladder.LadderError, match="ladder is off"):
        ladder.chore("x", settings={})


def test_local_http_and_remote_https_are_allowed():
    for url in ("http://localhost:11434/v1", "http://127.0.0.1:8080/v1", "http://[::1]:1/v1", "https://example.com/v1"):
        assert ladder.config({"ladder": {"base_url": url, "model": "m"}})[0]["base_url"] == url


@pytest.mark.parametrize("status, body, location, message", [
    (500, {"error": "x"}, None, "answered 500"),
    (200, b"not json", None, "did not answer with JSON"),
    (200, {"choices": []}, None, "without a message"),
    (302, b"", "https://elsewhere.example/v1/chat/completions", "answered 302"),
])
def test_failures_are_plain_and_never_follow_a_redirect(server, status, body, location, message):
    server["reply"].update(status=status, body=body, location=location)
    with pytest.raises(ladder.LadderError, match=message):
        ladder.chore("x", settings={"ladder": {"base_url": server["url"], "model": "m"}})
    assert len(server["seen"]) == 1


def test_too_much_text_is_refused_before_sending(server):
    with pytest.raises(ladder.LadderError, match="longer than"):
        ladder.chore("x", "y" * ladder.MAX_INPUT, {"ladder": {"base_url": server["url"], "model": "m"}})
    assert server["seen"] == []


@pytest.fixture
def configured(server, tmp_path, monkeypatch):
    """Your settings, in a throwaway folder, pointing the ladder at the stand-in server."""
    from titrate import config

    for var in ("APPDATA", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(var, str(tmp_path / "appconfig"))
    config.save_settings({"ladder": {"base_url": server["url"], "model": "small"}})
    return server


def test_the_chore_command(configured, tmp_path, capsys):
    from titrate import cli

    log = tmp_path / "ci.log"
    log.write_text("test_a FAILED\n", encoding="utf-8")
    assert cli.main(["chore", "Which tests failed?", "--file", str(log)]) == 0
    out = capsys.readouterr()
    assert out.out.strip() == "three bullet points" and "small: 120 tokens in, 30 out" in out.err
    assert "test_a FAILED" in configured["seen"][0]["body"]["messages"][1]["content"]


def test_the_chore_command_without_a_ladder(tmp_path, monkeypatch, capsys):
    from titrate import cli

    for var in ("APPDATA", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(var, str(tmp_path / "appconfig"))
    assert cli.main(["chore", "anything"]) == 2
    assert "ladder is off" in capsys.readouterr().err


def test_the_mcp_tool_exists_only_with_a_ladder_and_works(configured, tmp_path, monkeypatch):
    pytest.importorskip("mcp")
    import asyncio

    monkeypatch.chdir(tmp_path)   # the tool sends only files inside the server's working folder

    from titrate.mcp_server import build_server

    assert "chore" not in {t.name for t in asyncio.run(build_server(catalog=object()).list_tools())}
    server = build_server(catalog=object(), ladder=True)
    assert "chore" in {t.name for t in asyncio.run(server.list_tools())}
    log = tmp_path / "ci.log"
    log.write_text("all green\n", encoding="utf-8")
    result = asyncio.run(server.call_tool("chore", {"task": "Did it pass?", "files": [str(log)]}))
    text = json.dumps(result, default=str)
    assert "three bullet points" in text and "smaller model" in text


def test_doctor_shows_the_ladder_and_its_work(configured, tmp_path):
    from titrate import doctor

    (tmp_path / "f.txt").write_text("x" * 400, encoding="utf-8")
    ladder.chore("Summarise", files=[str(tmp_path / "f.txt")])
    data = doctor.report(tmp_path / "home")
    assert data["ladder"]["model"] == "small" and data["ladder"]["chores"] == 1
    assert "Model ladder: small at 127.0.0.1; 1 chore since" in doctor.render(data)
    assert "about 100 tokens of files" in doctor.render(data)


def test_the_ladder_evaluation_runs_every_chore(configured, monkeypatch):
    from pathlib import Path

    import yaml

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parent.parent / "tools"))
    import eval_ladder

    counting = ladder._count
    chores = yaml.safe_load(eval_ladder.CHORES.read_text(encoding="utf-8"))
    assert len(chores) == 10 and all(c["contains"] and c["files"] for c in chores)
    result = eval_ladder.evaluate(chores)
    assert result["chores"] == 10 and result["errors"] == 0 and result["passed"] == 0   # the stand-in answers nonsense
    assert result["saved_tokens"] > 0 and len(configured["seen"]) == 10
    assert eval_ladder.passes("The answer is No: 8080 and 8443", chores[3])
    assert not eval_ladder.passes("They are not the same: 8080 and 8443", chores[3])
    assert eval_ladder.passes("3", chores[6]) and not eval_ladder.passes("13", chores[6])
    assert ladder._count is counting   # counting is back for whatever runs next


def test_an_ai_tool_can_hand_over_only_plain_files_in_its_folder(tmp_path):
    work = tmp_path / "work"
    (work / "logs").mkdir(parents=True)
    (work / "logs" / "build.log").write_text("ok", encoding="utf-8")
    assert ladder.shareable("logs/build.log", work) == (work / "logs" / "build.log").resolve()
    assert ladder.shareable(str(work / "logs" / "build.log"), work).name == "build.log"
    for name in ["../outside.txt", str(tmp_path / "x.txt"), ".env", "config/.secrets/a.txt", "id_rsa", "deploy.pem",
                 "credentials.json", "secrets.yaml", "github.token", ".git/config", "terraform.tfstate", "sa-key.json"]:
        with pytest.raises(ladder.LadderError, match="not sent"):
            ladder.shareable(name, work)
    for name in ("docs/tokens.md", "tests/test_tokens.py", "design_tokens.json"):   # ordinary names are fine
        assert ladder.shareable(name, work).name == Path(name).name
    for wide in (Path(tmp_path.anchor), Path.home()):
        with pytest.raises(ladder.LadderError, match="too wide"):
            ladder.shareable("anything.txt", wide)


def test_plain_http_to_this_machine_never_goes_through_a_proxy(server, monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")   # nothing listens there: using it would fail
    monkeypatch.setenv("NO_PROXY", "")
    result = ladder.chore("x", settings={"ladder": {"base_url": server["url"], "model": "m"}})
    assert result["answer"] == "three bullet points"


def test_odd_addresses_answers_and_ledgers_are_handled(server, tmp_path):
    for url, message in [("https://user:pass@example.com/v1", "plain address"), ("https://example.com/v1?a=1", "plain address"),
                         ("https://example.com:port/v1", "not a number")]:
        assert message in ladder.config({"ladder": {"base_url": url, "model": "m"}})[1]
    server["reply"]["body"] = {"choices": [{"message": {"content": [{"text": "part one, "}, {"text": "part two"}]}}],
                               "usage": {"prompt_tokens": "n/a", "completion_tokens": {"x": 1}}}
    result = ladder.chore("x", settings={"ladder": {"base_url": server["url"], "model": "m"}})
    assert result["answer"] == "part one, part two" and result["prompt_tokens"] == 0 == result["completion_tokens"]
    ladder.ledger_path().write_text('{"chores": "many", "file_chars": -5, "since": 7}', encoding="utf-8")
    assert ladder.ledger() == {}
    ladder.chore("x", settings={"ladder": {"base_url": server["url"], "model": "m"}})
    assert ladder.ledger()["chores"] == 1


def test_no_chore_tool_on_the_shared_http_server(monkeypatch):
    pytest.importorskip("mcp")
    from titrate import mcp_server

    built = {}
    monkeypatch.setattr(mcp_server, "open_memory", lambda hold=False: None)
    monkeypatch.setattr(mcp_server, "build_server", lambda **kw: built.update(kw) or (_ for _ in ()).throw(SystemExit(0)))
    monkeypatch.setattr("titrate.ladder.config", lambda settings=None: ({"model": "m"}, ""))
    with pytest.raises(SystemExit):
        mcp_server.main(("127.0.0.1", 8766))
    assert built["ladder"] is False


def test_the_mcp_tool_refuses_a_file_outside_its_folder(configured, tmp_path, monkeypatch):
    pytest.importorskip("mcp")
    import asyncio

    from mcp.server.fastmcp.exceptions import ToolError

    from titrate.mcp_server import build_server

    (tmp_path / "work").mkdir()
    monkeypatch.chdir(tmp_path / "work")
    (tmp_path / "private.txt").write_text("secret", encoding="utf-8")
    with pytest.raises(ToolError, match="outside the working folder"):
        asyncio.run(build_server(catalog=object(), ladder=True).call_tool(
            "chore", {"task": "repeat it", "files": [str(tmp_path / "private.txt")]}))
    assert configured["seen"] == []
