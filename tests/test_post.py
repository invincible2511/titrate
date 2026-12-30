"""tools/post.py checks a release post, links to X and sends it to Bluesky once."""

import io
import json
import sys
import urllib.error
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import post  # noqa: E402

GOOD = "Caf\u00e9 \U0001f389 Titrate 0.12.0 is out (free).\n\nSee https://example.org/a?b=1&c=(2)."


def test_x_counts_links_as_23_and_emoji_as_2():
    assert post.length_on_x("abc") == 3
    assert post.length_on_x("\U0001f389\u6f22") == 4
    assert post.length_on_x("a https://example.org/" + "x" * 100) == 2 + 23


@pytest.mark.parametrize(("text", "why"), [
    ("", "no https link"), ("no link", "no https link"), ("a" * 257 + " https://a.example", "X counts 281"),
    ("a https://a.example/" + "x" * 290, "Bluesky takes 300"), ("@someone https://a.example", "names an account"),
    ("one \u2014 two https://a.example", "long dash"), ("a\u200bb https://a.example", "hidden"), ("a\tb https://a.example", "hidden"),
    ("```x https://a.example", "backtick"),
])
def test_what_cannot_be_posted(text, why, monkeypatch, capsys):
    monkeypatch.setenv("POST", text)
    assert post.main([]) == 1
    assert why in capsys.readouterr().err


def test_the_page_opens_x_with_exactly_this_text(monkeypatch, capsys):
    monkeypatch.setenv("POST", GOOD.replace("\n", "\r\n") + "\n")
    assert post.problems(GOOD) == []
    assert post.main([]) == 0
    out = capsys.readouterr().out
    link = out.split("[Post on X](")[1].split(")")[0]
    assert parse_qs(urlsplit(link).query) == {"text": [GOOD]}


def test_links_on_bluesky_are_counted_in_bytes():
    made = post.record(GOOD)
    [link] = made["facets"]
    raw = GOOD.encode()[link["index"]["byteStart"]:link["index"]["byteEnd"]].decode()
    assert raw == link["features"][0]["uri"] == "https://example.org/a?b=1&c=(2"
    assert made["createdAt"].endswith("Z")


@pytest.fixture
def bluesky(monkeypatch):
    """Stands in for the server: keeps what was posted, and lets one password in."""
    posts, calls = [], []

    def urlopen(request, timeout):
        name = urlsplit(request.full_url).path.rsplit("/", 1)[-1]
        body = json.loads(request.data) if request.data else None
        calls.append(name)
        if name == "com.atproto.server.createSession":
            if body["password"] != "right":
                raise urllib.error.HTTPError(request.full_url, 401, "no", {}, io.BytesIO(b"right"))
            answer = {"did": "did:plc:me", "handle": "me.example", "accessJwt": "token"}
        elif name == "com.atproto.repo.listRecords":
            answer = {"records": posts}
        else:
            assert request.get_header("Authorization") == "Bearer token"
            posts.append({"uri": f"at://did:plc:me/{body['collection']}/k{len(posts)}", "value": body["record"]})
            answer = posts[-1]
        return io.BytesIO(json.dumps(answer).encode())

    monkeypatch.setattr(post.urllib.request, "urlopen", urlopen)
    monkeypatch.setenv("POST", GOOD)
    monkeypatch.setenv("BLUESKY_HANDLE", "me.example")
    monkeypatch.setenv("BLUESKY_APP_PASSWORD", "right")
    return posts


def test_a_second_run_does_not_post_again(bluesky, capsys):
    for _ in range(2):
        assert post.main(["--bluesky"]) == 0
        assert "https://bsky.app/profile/me.example/post/k0" in capsys.readouterr().out
    assert [p["value"]["text"] for p in bluesky] == [GOOD]


def test_a_wrong_password_is_said_without_showing_anything(bluesky, monkeypatch, capsys):
    monkeypatch.setenv("BLUESKY_APP_PASSWORD", "secret-wrong")
    assert post.main(["--bluesky"]) == 1
    said = capsys.readouterr()
    assert "Check the handle and the app password" in said.err
    assert "secret-wrong" not in said.out + said.err
