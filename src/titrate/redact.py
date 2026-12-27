"""Take secrets out of text one AI session sends another. It catches well-known shapes and values named as a password, key
or token, not every secret."""

from __future__ import annotations

import re

# what it is, and how it looks; with groups, only the second one is the secret
SHAPES = [(name, re.compile(pattern, re.S)) for name, pattern in (
    ("private key", r"-----BEGIN [A-Z ]{0,30}PRIVATE KEY(?: BLOCK)?-----.*?"
                    r"(?:-----END [A-Z ]{0,30}PRIVATE KEY(?: BLOCK)?-----|\Z)"),
    ("AWS key", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("GitHub token", r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{50,})"),
    ("GitLab token", r"\bglpat-[\w-]{20,}"),
    ("Slack token", r"\b(?:xox[a-z]|xapp)-[A-Za-z0-9-]{10,}|https://hooks\.slack\.com/services/[\w/]+"),
    ("API key", r"\b(?:sk-(?=[A-Za-z_-]{0,60}\d)[\w-]{20,}|[sr]k_(?:live|test)_[A-Za-z0-9]{16,}|AIza[\w-]{35}|"
                r"npm_[A-Za-z0-9]{36}|pypi-[\w-]{50,}|hf_[A-Za-z0-9]{30,}|gsk_[A-Za-z0-9]{30,}|whsec_[\w+/=]{20,}|"
                r"dop_v1_[0-9a-f]{40,}|GOCSPX-[\w-]{20,}|ya29\.[\w-]{20,}|SG\.[\w-]{16,}\.[\w-]{16,})"),
    ("JSON web token", r"\beyJ[\w-]{8,}\.eyJ[\w-]{8,}\.[\w-]*"),
    # up to the last @ before the host, or else one with a / in it; a port is not a password
    ("password", r"""(://[^\s/:@]{0,100}:)(?!\d{1,5}/)([^\s/"'<>]{1,200}(?=@)|[^\s@"'<>]{1,200}(?=@))"""),
)]
BEARER = re.compile(r"\b(bearer\s+|authorization:\s*basic\s+)([\w.~+/=-]{16,})", re.I)
NAMED = re.compile(r"""
    ((?: password | passwd | passphrase | _pass | (?<=_)pwd | \bpwd(?==) | secret[ _-]?key(?:_base)? | secret | token
       | (?:api|access|account|private)[ _-]?key ) ["']?)
    (\s*(?:=>|:=|=)\s* | \s*:\s* | \s+is\s+ | (?<=[a-z])\s+(?=\S))
    ("[^"\n]{4,}" | '[^'\n]{4,}' | (?:[^\s"',;] | ,(?=[^\s"'])){6,})""", re.I | re.X)
FLAG = re.compile(r"(?<!\S)--?[\w-]*$")
CALL = re.compile(r"[A-Za-z_][\w.]*[(\[]|[A-Za-z_]\w*(\.[A-Za-z_]\w*)+$")   # or an attribute
PLACEHOLDER = re.compile(r"""
    \$\{?\w+\}?$ | [<{%] | \[removed | [*x.]+$
    | [A-Za-z]+(_([A-Za-z]+|v?\d{1,3}))+$                                        # a variable
    | ~?\.{0,2}/ | [A-Za-z]:[\\/] | [\w.-]+(/[\w.-]+)*/[\w.-]+\.[a-z]{1,5}$      # a path
    | (none|true|false|null|nil|undefined|required|optional|string|expired|missing|invalid|password|secret)$""", re.I | re.X)
WORD = r"(?:[A-Za-z]+|\d{1,4}|(?:oauth|sha|base|md|utf|v|http|aes|hs|rs|es|ed|x)\d+)"
WORDS = re.compile(rf"{WORD}(?:-{WORD})*$", re.I)


def _is_secret(name: str, link: str, value: str) -> bool:
    """Whether the value after a name such as `token` is one, rather than code, a placeholder or ordinary words."""
    quoted = value[0] in "\"'"
    value = value.strip("\"'") if quoted else value.rstrip(".!?)")
    if len(value) < 4 or PLACEHOLDER.match(value) or (not quoted and CALL.match(value)):
        return False
    if quoted:
        return len(value) >= 8 or not value.isalpha()
    if "=" in link and link == link.strip():   # password=value, as in a shell or a settings file
        return len(value) >= 6 and not (value.isdigit() and "pass" not in name.lower())
    return not WORDS.match(value) and re.search(r"\d|[!@#$%^&*]", value) is not None and not value.replace(".", "").isdigit()


def redact(text: str) -> tuple[str, list[str]]:
    """The text with `[removed: <what it was>]` in place of each secret, and what was removed."""
    found = []

    def take(name: str, match: re.Match) -> str:
        found.append(name)
        return f"{match[1] if match.re.groups else ''}[removed: {name}]"

    def take_bearer(match: re.Match) -> str:
        return match[0] if WORDS.match(match[2]) or not re.search(r"\d", match[2]) else take("access token", match)

    def take_named(match: re.Match) -> str:
        name, link, value = match.groups()
        if link.isspace() and not FLAG.search(text[max(0, match.start() - 40):match.start()]):   # only `--password value`
            return match[0]
        if not _is_secret(name, link, value):
            return match[0]
        found.append("secret")
        return f"{name}{link}[removed: secret]"

    for name, shape in SHAPES:
        text = shape.sub(lambda m, name=name: take(name, m), text)
    text = BEARER.sub(take_bearer, text)
    return NAMED.sub(take_named, text), found
