"""Questions and looks in a terminal, with the keys and the terminal played by the test."""

import io

import pytest
from second_brain import look

from titrate import ask


@pytest.fixture
def keys(monkeypatch):
    def press(*pressed):
        left = list(pressed)
        monkeypatch.setattr(ask, "redraws", lambda: True)
        monkeypatch.setattr(ask, "key", lambda: left.pop(0))
        return left

    return press


@pytest.fixture
def types(monkeypatch):
    def answers(*said):
        left = list(said)
        monkeypatch.setattr(ask, "redraws", lambda: False)
        monkeypatch.setattr("builtins.input", lambda prompt="": left.pop(0))

    return answers


THREE = [("One", "1st"), ("Two", "2nd"), ("Three", "3rd")]


@pytest.mark.parametrize("pressed, chosen", [
    ([ask.ENTER], "1st"), ([ask.DOWN, ask.ENTER], "2nd"), ([ask.UP, ask.ENTER], "3rd"), (["2", ask.ENTER], "2nd"),
    ([ask.DOWN] * 3 + [ask.ENTER], "1st"), (["9", "x", "", "²", ask.SPACE, ask.ENTER], "1st")])
def test_arrows_and_numbers_move_through_a_menu(keys, capsys, pressed, chosen):
    left = keys(*pressed)
    assert ask.Asker().select("Which?", THREE) == chosen and left == []
    out = capsys.readouterr().out
    assert "\x1b[?25l" in out and out.endswith("\x1b[?25h")   # the cursor comes back


def test_a_menu_starts_at_its_default(keys):
    keys(ask.ENTER)
    assert ask.Asker().select("Which?", THREE, default="3rd") == "3rd"


def test_space_ticks_and_unticks(keys):
    keys(ask.SPACE, ask.DOWN, ask.SPACE, ask.ENTER)
    assert ask.Asker().checkbox("Which?", [("One", "1", True), ("Two", "2", False), ("Three", "3", True)]) == ["2", "3"]


def test_the_cursor_comes_back_after_ctrl_c(monkeypatch, capsys):
    monkeypatch.setattr(ask, "redraws", lambda: True)
    monkeypatch.setattr(ask, "key", lambda: ask._named("\x03"))
    with pytest.raises(KeyboardInterrupt):
        ask.Asker().select("Which?", THREE)
    assert capsys.readouterr().out.endswith("\x1b[?25h")


def test_long_lists_and_lines_fit_the_window(keys, monkeypatch, capsys):
    monkeypatch.setattr(ask.shutil, "get_terminal_size", lambda: type("Size", (), {"lines": 8, "columns": 40}))
    keys(*[ask.DOWN] * 29, ask.ENTER)
    many = [(f"Choice {i} " + "long " * 30, i) for i in range(30)]
    assert ask.Asker().select("Which?", many) == 29
    drawn = [line for line in capsys.readouterr().out.split("\n") if "Choice" in line]
    assert max(len(line.replace("\r\x1b[2K", "").replace("\x1b[?25l", "").replace("\x1b[5A", "")) for line in drawn) < 40


def test_without_a_redrawing_terminal_numbers_are_typed(types, capsys):
    types("7", "two", "2")
    assert ask.Asker().select("Which?", THREE) == "2nd"
    types("1", "3", "")
    assert ask.Asker().checkbox("Which?", [("One", "1", True), ("Two", "2", False), ("Three", "3", False)]) == ["3"]
    assert "\x1b" not in capsys.readouterr().out


@pytest.mark.parametrize("said, default, answer", [("", True, True), ("", False, False), ("Y", False, True), ("no", True, False)])
def test_yes_or_no(types, said, default, answer):
    types("maybe", said)
    assert ask.Asker().confirm("Sure?", default) is answer


def test_the_end_of_input_counts_as_leaving(monkeypatch):
    monkeypatch.setattr("builtins.input", lambda prompt="": (_ for _ in ()).throw(EOFError()))
    with pytest.raises(KeyboardInterrupt):
        ask.Asker().confirm("Sure?")


class Screen(io.StringIO):
    encoding = "utf-8"

    def isatty(self):
        return True


@pytest.fixture
def screen(monkeypatch):
    monkeypatch.setenv("TERM", "xterm")
    monkeypatch.delenv("NO_COLOR", raising=False)
    return Screen()


def test_only_a_person_sees_colour(screen, monkeypatch):
    assert look.paint("hi", "bold", stream=screen) == "\x1b[1mhi\x1b[0m"
    assert look.paint("hi", "bold", stream=io.StringIO()) == "hi"
    monkeypatch.setenv("NO_COLOR", "1")
    assert look.paint("hi", "bold", stream=screen) == "hi" and look.redraws(screen)
    monkeypatch.setenv("TERM", "dumb")
    assert not look.redraws(screen)


def test_a_mark_the_terminal_cannot_write_becomes_plain(screen, monkeypatch):
    monkeypatch.setenv("NO_COLOR", "1")
    assert look.mark("good", screen) == "\u2713"
    screen.encoding = "cp437"
    assert look.mark("good", screen) == "ok"
