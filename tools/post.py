"""Check a post about a release, link to X with the text filled in, or send it to Bluesky.

    POST="Titrate 0.12.0 is out. https://..." python tools/post.py            # check it and print the page for the reviewer
    POST=... BLUESKY_HANDLE=... BLUESKY_APP_PASSWORD=... python tools/post.py --bluesky

Run by .github/workflows/post.yml. X's posting service costs money, so a person presses Post there. On Bluesky the approval
of the workflow is that press.
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from urllib.parse import quote, urlencode

LINK = re.compile(r"https://[^\s<>\"']*[^\s<>\"'.,;:!?)]")
MOST = 280   # of X, which counts every link as 23
MOST_BLUESKY = 300   # which counts a link in full
BLUESKY = "https://bsky.social/xrpc/"
KIND = "app.bsky.feed.post"


def length_on_x(text: str) -> int:
    """github.com/twitter/twitter-text, config/v3.json: most scripts count once per letter, others and emoji twice."""
    once = ((0, 4351), (8192, 8205), (8208, 8223), (8242, 8247))
    rest, links = LINK.subn("", text)
    return 23 * links + sum(1 if any(a <= ord(c) <= b for a, b in once) else 2 for c in rest)


def problems(text: str) -> list[str]:
    found = []
    if not LINK.search(text):
        found.append("there is no https link in it")
    if (n := length_on_x(text)) > MOST:
        found.append(f"X counts {n} characters, and {MOST} is the most")
    if len(text) > MOST_BLUESKY:
        found.append(f"it has {len(text)} characters, and Bluesky takes {MOST_BLUESKY}")
    if re.search(r"(?<!\S)@\w", text):
        found.append("it names an account with @, which would notify that person")
    if re.search(r"[`\u2013\u2014]", text) or not text.replace("\n", "").isprintable():
        found.append("it has a long dash, a backtick or a hidden character")
    return found


def page(text: str) -> str:
    link = f"https://x.com/intent/tweet?text={quote(text, safe='')}"
    return (f"## Ready to post\n\n```text\n{text}\n```\n\n{length_on_x(text)} of {MOST} characters.\n\n"
            f"**[Post on X]({link})** opens X with this text. Nothing is posted until you press Post there.\n\n"
            "**Bluesky** gets it when you approve this run, if an account is set up.\n")


def record(text: str) -> dict:
    links = [{"index": {"byteStart": len(text[:m.start()].encode()), "byteEnd": len(text[:m.end()].encode())},
              "features": [{"$type": "app.bsky.richtext.facet#link", "uri": m[0]}]} for m in LINK.finditer(text)]
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    return {"$type": KIND, "text": text, "createdAt": now, "langs": ["en"], "facets": links}


def _call(name: str, body: dict | None = None, token: str = "") -> dict:
    headers = {"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})}
    request = urllib.request.Request(BLUESKY + name, json.dumps(body).encode() if body else None, headers)
    with urllib.request.urlopen(request, timeout=30) as answer:
        return json.load(answer)


def send(text: str, handle: str, password: str) -> str:
    """Posts it once, and returns its address: a second run of the workflow finds the post that is there."""
    me = _call("com.atproto.server.createSession", {"identifier": handle, "password": password})
    latest = _call("com.atproto.repo.listRecords?" + urlencode({"repo": me["did"], "collection": KIND, "limit": 25}))
    there = [r["uri"] for r in latest["records"] if r["value"].get("text") == text]
    uri = there[0] if there else _call("com.atproto.repo.createRecord",
                                       {"repo": me["did"], "collection": KIND, "record": record(text)}, me["accessJwt"])["uri"]
    return f"https://bsky.app/profile/{me['handle']}/post/{uri.rsplit('/', 1)[-1]}"


def main(argv: list[str]) -> int:
    text = os.environ.get("POST", "").replace("\r\n", "\n").strip()
    if found := problems(text):
        print("This cannot be posted: " + "; ".join(found), file=sys.stderr)
        return 1
    if argv != ["--bluesky"]:
        print(page(text))
        return 0
    try:
        print(f"Posted: {send(text, os.environ['BLUESKY_HANDLE'], os.environ['BLUESKY_APP_PASSWORD'])}")
    except urllib.error.HTTPError as exc:   # its body may repeat what was sent, so only the code is shown
        print(f"Bluesky answered {exc.code}. " + ("Check the handle and the app password." if exc.code == 401 else ""), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
