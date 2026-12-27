"""Secrets taken out of text before another session reads it."""

import time

import pytest

from titrate.redact import redact

# put together here, so that no scanner takes this file for a leak
A36, A40 = "a1B2c3D4e5F6" * 3, "Zz9" * 14
SECRETS = {
    "GitHub token": ["gh" + "p_" + A36, "github" + "_pat_" + "a1_B" * 13],
    "AWS key": ["AK" + "IA" + "ABCDEFGH12345678"],
    "GitLab token": ["gl" + "pat-" + A36],
    "Slack token": ["xo" + "xb-" + "1234567890-abcdef", "https://hooks.slack" + ".com/services/T0/B0/xyz"],
    "API key": ["GOC" + "SPX-" + A36, "S" + "G." + A36 + "." + A36, "gs" + "k_" + A36, "wh" + "sec_" + A36, "ya" + "29." + A36,
                "do" + "p_v1_" + "0a1b" * 16, "sk" + "-or-v1-" + "0a1b" * 16, "sk" + "-ant-api03-" + A36, "sk" + "_live_" + A36, "AI" + "za" + A40[:35], "np" + "m_" + A36, "h" + "f_" + A36],
    "JSON web token": ["ey" + "JhbGciOiJIUzI1NiJ9.ey" + "JzdWIiOiIxMjM0In0.c2lnbmF0dXJl"],
    "private key": ["-----BEGIN RSA PRIVATE" + " KEY-----\nMIIE\nabc\n-----END RSA PRIVATE" + " KEY-----",
                    "-----BEGIN PRIVATE" + " KEY-----\ncut off here",
                    "-----BEGIN PGP PRIVATE" + " KEY BLOCK-----\nabc\n-----END PGP PRIVATE" + " KEY BLOCK-----"],
}


@pytest.mark.parametrize("name, secret", [(n, s) for n, found in SECRETS.items() for s in found])
def test_well_known_secrets_are_replaced_by_what_they_were(name, secret):
    assert redact(f"use {secret}") == (f"use [removed: {name}]", [name])


@pytest.mark.parametrize("text, left", [
    ("password=hunter22 works", "password=[removed: secret] works"),
    ("DB_PASSWORD: 'correct horse 1'", "DB_PASSWORD: [removed: secret]"),
    ("the password is hunter22", "the password is [removed: secret]"),
    ('{"api_key": "abc123def"}', '{"api_key": [removed: secret]}'),
    ("password=12345678", "password=[removed: secret]"),
    ("client_secret => s3cr3t!x", "client_secret => [removed: secret]"),
    ("password=correcthorsebatterystaple", "password=[removed: secret]"),
    ('password = "SuperSecretPass"', "password = [removed: secret]"),
    ('password="Xk9(vQ2!mz7"', "password=[removed: secret]"),
    ("password=$tr0ngP@ss99", "password=[removed: secret]"),
    ("password=Ab1,xyz98765", "password=[removed: secret]"),
    ("DB_PASS=hunter22", "DB_PASS=[removed: secret]"),
    ("MYSQL_PWD=hunter22", "MYSQL_PWD=[removed: secret]"),
    ("SECRET_KEY_BASE=0a1b2c3d", "SECRET_KEY_BASE=[removed: secret]"),
    ("the api key is a1b2c3d4e5.", "the api key is [removed: secret]"),
    ("run it with --password S3cret998x", "run it with --password [removed: secret]"),
    ("redis://:pw1234@host", "redis://:[removed: password]@host"),
    ("postgres://u:p@ssW0rd99@db/x", "postgres://u:[removed: password]@db/x"),
    ("postgres://u:pa/ss1@db/x", "postgres://u:[removed: password]@db/x"),
    ("postgres://app:pa55@db/x", "postgres://app:[removed: password]@db/x"),
    ("Authorization: Bearer abcdef0123456789abcd", "Authorization: Bearer [removed: access token]"),
])
def test_values_named_as_secrets_are_replaced(text, left):
    assert redact(text)[0] == left


@pytest.mark.parametrize("text", [
    "token: expired tokens return 401 now", "password = os.environ['DB_PASSWORD']", "token: str = field(default=None)",
    "secret = get_secret('x1')", "API_KEY=$API_KEY_2", "password=<your password 1>", "max_tokens=150000",
    "fixed in fc449abfe30d3b49b8cb6f78b2c3c19e33a49a83", "see https://example.com/a:b@2x.png", "the token is missing",
    "bearer authentication-is-not-supported", "src/app/token.py: line 12",
    "The token is base64-encoded", "secret is sha256-hashed", "token: OAuth2, not basic", "token is 401-only now",
    "the password is required!", "token is missing!", "pwd: /srv/dev/project2/src", "pwd=/srv/dev/project2/src",
    "token = settings.API_TOKEN_V2", "token=process.env.TOKEN_2", "token: refresh_token_v2", "token = refresh",
    "rename api_key -> token: tests/test_auth2.py", "basic tests/unit/test_login2.py", "bearer oauth2-proxy-config",
    "sk-learn-based-classifier-pipeline", "password=${DB_PASSWORD}", "http://localhost:3000/@scope/pkg", "password: ********",
    "all tests pass: 12 of 12", "the token expires in 3600s", '"token": "string"', "pass the token as x-auth-v2", "the secret is in the vault", "skip-ci sk-short"])
def test_ordinary_text_and_code_are_left_alone(text):
    assert redact(text) == (text, [])


def test_several_secrets_are_each_named_once():
    text, found = redact(f"password=abc12345 and {SECRETS['AWS key'][0]} and token={SECRETS['GitHub token'][0]}")
    assert found == ["AWS key", "GitHub token", "secret"]
    assert text == "password=[removed: secret] and [removed: AWS key] and token=[removed: GitHub token]"


@pytest.mark.parametrize("text", ["a" * 4000, "sk-" * 1300, "eyJ" * 1300, "password " * 440, "://a:" * 800, "-----BEGIN " * 360,
                                  "bearer " * 570, "token=" * 660, "'\"" * 2000])
def test_no_message_takes_long(text):
    started = time.perf_counter()
    redact(text)
    assert time.perf_counter() - started < 1
