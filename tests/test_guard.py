"""The guard stops shell commands that match your rules or the project's, and lets everything else through."""

import io
import json
import subprocess
import sys

import pytest

from titrate import cli, config, doctor, guard, install

EXE = "/opt/titrate/bin/titrate"


@pytest.fixture
def settings(tmp_path, monkeypatch):
    """Your settings in a throwaway folder; returns a function that saves a [guard] table there."""
    for var in ("APPDATA", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(var, str(tmp_path / "appconfig"))
    for var in ("LOCALAPPDATA", "XDG_CACHE_HOME"):
        monkeypatch.setenv(var, str(tmp_path / "cache"))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)

    def save(table):
        config.save_settings({"guard": table})

    return save


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A project folder whose titrate.toml the guard reads; returns a function that writes that file."""
    folder = tmp_path / "work"
    folder.mkdir()
    monkeypatch.setattr("titrate.project.find_project", lambda start: folder / "titrate.toml")

    def write(text):
        (folder / "titrate.toml").write_text(text, encoding="utf-8")
        return folder

    return write


def event(command, cwd, tool="Bash"):
    return json.dumps({"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": {"command": command},
                       "cwd": str(cwd)})


def test_a_rule_is_a_phrase_or_phrases_that_must_all_appear():
    rules, problems = guard.parse({"tf": "Terraform  Apply", "push": ["git push", "--force"], "empty": "", "odd": 5,
                                   "many": ["xyz"] * 9, "long": "x" * 201, "bad" + chr(27) + "name": "rm -rf", "tiny": "e"})
    assert rules == [("tf", ("terraform apply",), "your settings"), ("push", ("git push", "--force"), "your settings")]
    assert len(problems) == 6
    assert guard.parse("not a table") == ([], ["guard in your settings must be a table of rules"])
    assert guard.parse(None) == ([], [])
    assert "only the first 64 rules" in guard.parse({f"r{i}": "xyz" for i in range(65)})[1][0]


@pytest.mark.parametrize("command, blocked", [
    ("TERRAFORM   apply -var env=prod", True),
    ("terraform plan -var env=prod", False),
    ("git push origin main --force", True),
    ("git push origin main", False),
    ("cat <<'EOF' > notes.txt\n" + "line\n" * 20_000 + "EOF\ngit push --force", True),   # checked to the very end
])
def test_matching(command, blocked):
    rules, _ = guard.parse({"tf": ["terraform apply", "prod"], "push": ["git push", "--force"]})
    assert bool(guard.blocking(command, rules)) is blocked


def test_a_matching_command_is_denied_with_the_rule_and_where_it_came_from(settings, tmp_path):
    settings({"terraform-in-prod": ["terraform apply", "prod"]})
    for tool in ("Bash", "PowerShell"):
        out = json.loads(guard.claude_code(event("terraform apply prod", tmp_path, tool)))["hookSpecificOutput"]
        assert out["hookEventName"] == "PreToolUse" and out["permissionDecision"] == "deny"
        assert "'terraform-in-prod' from your settings" in out["permissionDecisionReason"]


@pytest.mark.parametrize("stdin", [
    event("terraform plan", "."), event("terraform apply prod", ".", tool="Edit"), "not json", "[]",
    json.dumps({"tool_name": "Bash", "tool_input": {"command": 5}}),
])
def test_everything_else_goes_through(settings, stdin):
    settings({"tf": ["terraform apply", "prod"]})
    assert guard.claude_code(stdin) == ""


def test_project_rules_add_to_yours(settings, project):
    settings({"mine": "rm -rf /"})
    folder = project("[guard]\nshared = 'kubectl delete'\nmine = 'nothing'\n")
    rules, _ = guard.rules_for(folder)
    assert [(name, where) for name, _, where in rules] == [
        ("mine", "your settings"), ("shared", "the project's titrate.toml"), ("mine", "the project's titrate.toml")]
    assert "from the project's titrate.toml" in guard.claude_code(event("kubectl delete pod x", folder))
    assert "from your settings" in guard.claude_code(event("rm -rf / --no-preserve-root", folder))


@pytest.mark.parametrize("text", ["[guard]\nx = 5\n", "guard = 3\n", "not toml [", "[guard]\n'a{4294967296}' = 'y'\n"])
def test_a_broken_project_file_never_costs_your_own_rules(settings, project, text, tmp_path):
    settings({"mine": "rm -rf /"})
    folder = project(text)
    assert guard.claude_code(event("rm -rf /", folder))
    assert doctor.report(tmp_path / "home", start=folder)["guard"]["rules"][0] == "mine"


def test_rules_survive_install_rewriting_the_settings(settings):
    table = {"a": ["git push", "--force"], "b": 'C:\\Windows say "no"'}
    settings(table)
    config.save_settings(config.load_settings())
    assert config.load_settings()["guard"] == table


def test_the_hook_command_and_install(settings, tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    monkeypatch.setattr(install.Path, "home", lambda: home)   # first: macOS keeps settings under it
    settings({"rm": "rm -rf"})
    monkeypatch.setattr("sys.stdin", io.StringIO(event("rm -rf build", tmp_path)))
    assert cli.main(["hook", "claude-code", "guard"]) == 0
    assert '"deny"' in capsys.readouterr().out
    install.install(home, EXE, hook=False, mcp=False, packs=None, features=("guard",))
    group = json.loads((home / ".claude" / "settings.json").read_text(encoding="utf-8"))["hooks"]["PreToolUse"][0]
    assert group["matcher"] == "Bash|PowerShell" and group["hooks"][0]["args"] == ["hook", "claude-code", "guard"]
    assert config.load_settings()["guard"] == {"rm": "rm -rf"}   # install keeps the rules as they are


def test_doctor_lists_the_rules_and_what_it_ignores(settings, tmp_path):
    settings({"rm": "rm -rf", "bad": 5})
    data = doctor.report(tmp_path / "home", start=tmp_path)
    assert data["guard"]["rules"] == ["rm"] and len(data["guard"]["problems"]) == 1
    text = doctor.render(data)
    assert "Guard: 1 rule (rm); not connected, run titrate install --guard" in text and "ignoring guard.'bad'" in text


def test_the_prompt_hook_never_loads_the_guard():
    code = ("import io, sys; sys.stdin = io.StringIO('{}'); from titrate import cli; cli.main(['hook', 'claude-code']);"
            " print('titrate.guard' in sys.modules)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.strip().endswith("False")
