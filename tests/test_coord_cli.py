"""`titrate coord`: what each action prints, its exit code, and where the session key comes from."""

import pytest

from titrate.cli import main


@pytest.fixture
def run(tmp_path, monkeypatch, capsys):
    (tmp_path / "proj" / ".git").mkdir(parents=True)
    monkeypatch.chdir(tmp_path / "proj")
    monkeypatch.delenv("TITRATE_COORD_KEY", raising=False)

    def call(*words: str):
        code = main(["coord", *words])
        out = capsys.readouterr()
        return code, out.out, out.err

    return call


def join(run, name: str) -> str:
    code, out, _ = run("join", "--name", name)
    assert code == 0 and f"Joined as {name}" in out
    return out.split("Key: ")[1].splitlines()[0]


def test_two_sessions_claim_check_and_release(run):
    a, b = join(run, "a"), join(run, "b")
    code, out, _ = run("claim", "--key", a, "src", "--reason", "login")
    assert (code, out) == (0, "Claimed src\n")

    code, out, _ = run("claim", "--key", b, "src/x.py", "docs")
    assert code == 1
    assert "Claimed docs" in out and "src/x.py is held by a until " in out and ": login" in out

    assert run("check", "src/x.py")[0] == 1
    assert run("check", "--key", a, "src/x.py")[:2] == (0, "Free\n")
    out = run("status")[1]
    assert "a (joined " in out and "  src until " in out and a not in out

    assert run("release", "--key", a)[1] == "Released src\n"
    assert run("release", "--key", a)[1] == "Nothing to release\n"
    assert run("check", "src/x.py")[0] == 0


def test_paths_are_read_from_the_current_folder(run, tmp_path, monkeypatch):
    key = join(run, "a")
    (tmp_path / "proj" / "src").mkdir()
    monkeypatch.chdir(tmp_path / "proj" / "src")
    assert run("claim", "--key", key, "x.py")[1] == "Claimed src/x.py\n"
    assert run("check", "x.py")[0] == 1
    assert run("release", "--key", key, "x.py")[1] == "Released src/x.py\n"


def test_messages_handoff_and_leave(run):
    a, b = join(run, "a"), join(run, "b")
    assert run("send", "--key", a, "b", "hello")[:2] == (0, "Sent to b\n")
    assert " a to b: hello" in run("inbox", "--key", b)[1]
    assert run("inbox", "--key", b)[1] == "No new messages\n"
    assert "hello" in run("inbox", "--key", b, "--all")[1]
    run("claim", "--key", a, "src")
    assert run("handoff", "--key", a, "tests left")[0] == 0
    assert "a to all (handoff): tests left" in run("inbox", "--key", b)[1]
    assert run("check", "src")[0] == 0
    assert run("leave", "--key", a)[0] == 0
    assert run("leave", "--key", b)[0] == 0
    assert run("status")[1] == "No sessions have joined in this project\n"


def test_key_comes_from_the_environment_and_errors_are_plain(run, monkeypatch):
    key = join(run, "a")
    code, _, err = run("claim", "src")
    assert code == 2 and "titrate coord join" in err
    monkeypatch.setenv("TITRATE_COORD_KEY", key)
    assert run("claim", "src")[0] == 0
    code, _, err = run("claim", "--key", "wrong", "src")
    assert code == 2 and "join again" in err


def test_deleting_data_on_uninstall_deletes_the_coord_state(run):
    from titrate import coord
    from titrate.install import uninstall

    join(run, "a")
    assert coord.state_dir().is_dir()
    uninstall(delete_data=True)
    assert not coord.state_dir().exists()
