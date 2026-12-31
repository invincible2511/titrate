"""How Titrate uses the titrate-second-brain package. The memory itself is tested in that package's own repository."""

import argparse
import re
from pathlib import Path

import pytest
import second_brain
from second_brain import cli as standalone
from second_brain import files, product, settings

import titrate
from titrate import cli, config


def actions(parser: argparse.ArgumentParser) -> dict[str, argparse.ArgumentParser]:
    return next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction)).choices


def options(parser: argparse.ArgumentParser) -> dict:
    return {(tuple(a.option_strings) or a.dest): (a.dest, a.nargs, a.default, type(a).__name__) for a in parser._actions
            if not isinstance(a, argparse._SubParsersAction)}


def test_the_memory_goes_by_titrates_names_and_folders():
    assert (product.NAME, product.COMMAND, product.SERVE, product.ON) == ("titrate", "titrate memory", "titrate mcp", False)
    assert config.settings_path().name == "titrate.toml" and config.settings_path().parent.name == "titrate"
    assert settings.default_data_dir().is_relative_to(config.config_dir())
    assert "titrate" in files.cache_dir().parts and not settings.load().enabled
    assert titrate.__version__ != second_brain.__version__


def test_every_note_command_of_the_package_is_here_with_the_same_options():
    mine = actions(actions(cli.build_parser())["memory"])
    theirs = {name: p for name, p in actions(standalone.build_parser()).items() if p.get_default("func") is standalone.cmd_notes}
    assert set(mine) == set(theirs)
    for name in theirs:
        assert options(mine[name]) == options(theirs[name]), name
    read, same = actions(mine["read"]), actions(theirs["read"])
    assert {n: options(p) for n, p in read.items()} == {n: options(p) for n, p in same.items()}


def test_messages_only_name_commands_that_exist():
    mine = actions(actions(cli.build_parser())["memory"])
    source = "".join(p.read_text("utf-8") for p in Path(second_brain.__file__).parent.glob("*.py") if p.stem not in ("wizard", "doctor"))
    named = set(re.findall(r"\{product\.COMMAND\}(?:\"\s*f?\")?\s*([a-z]+)", source))
    assert named and named <= set(mine) | {"command"}, named - set(mine)


def test_a_note_can_be_added_found_forgotten_and_put_back(make_cfg, tmp_path, monkeypatch, capsys):
    make_cfg()
    monkeypatch.chdir(tmp_path)
    assert cli.main(["memory", "add", "Pin Kafka clients to 3.7", "--tags", "kafka"]) == 0
    out = capsys.readouterr().out
    assert "Saved in your notes for every project" in out and "titrate memory forget" in out
    assert cli.main(["memory", "add", "Pin Kafka clients to 3.7"]) == 1   # the same words again
    assert "--anyway" in capsys.readouterr().out
    assert cli.main(["memory", "forget", "Pin Kafka clients to 3.7"]) == 0
    assert "titrate memory forget --undo" in capsys.readouterr().out
    assert cli.main(["memory", "forget", "--undo"]) == 0
    capsys.readouterr()
    assert cli.main(["memory", "read", "search", "--q", "kafka"]) == 0
    assert "Pin Kafka clients to 3.7" in capsys.readouterr().out


@pytest.mark.parametrize("command", [["add", "x"], ["forget", "x"], ["check"], ["import", "x"]])
def test_with_memory_off_each_command_says_how_to_turn_it_on(command, capsys):
    assert cli.main(["memory", *command]) == 1
    assert capsys.readouterr().err == "titrate: memory is off; turn it on with: titrate memory on\n"


def test_the_tests_run_with_the_version_that_is_installed_for_users():
    root = Path(__file__).parents[1]
    wanted = re.search(r'"(titrate-second-brain[^"]+)"', (root / "pyproject.toml").read_text("utf-8"))[1]
    assert wanted in (root / "requirements-dev.txt").read_text("utf-8").splitlines()
