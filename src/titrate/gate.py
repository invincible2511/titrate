"""Gate: keeps several sessions running heavy commands at once from bringing the machine down.

Every shell command passes it, whatever it runs. There is no list of heavy tools, only a short one of commands that are
always quick: the gate looks at the machine's memory now, and at how long the same command took before. It holds a command
back only when
- memory is nearly gone, unless the command is known to be quick, or
- the command is known to be heavy, and enough heavy ones run already (only one when memory is tight or the CPU is busy).

A command held back waits a little, then the AI is told to try again later. Nothing is ever killed, and any problem in
the gate itself lets the command through. Commands are remembered as hashes, never as text.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from second_brain import locks

from . import pressure, router
from .config import config_dir, load_settings

SHELL_TOOLS = ("Bash", "PowerShell")
EVENTS = ("PreToolUse", "PostToolUse", "PostToolUseFailure")
HEAVY_SECONDS = 20     # a command that takes this long on average is heavy
LIGHT_SECONDS = 3
RUNNING_SECONDS = 15   # one we know nothing about counts as heavy once it has run this long
HOOK_WAIT = 20         # seconds a hook waits for room before it answers
RETRY_SECONDS = 60
ASK_AFTER = 3          # refusals in a row before the user decides instead
ALLOWED_SECONDS = 600  # how long a command the user let through may still start
LOCK_WAIT = 0.5
STEP = 2.0
MAX_SHAPES = 500
MAX_COMMAND = 20_000   # characters of a command that are looked at
BEAT = 10
AGENT_WAIT = 60        # `titrate run` inside Claude Code, which ends a command after two minutes unless told otherwise
NESTED = "TITRATE_GATE"   # set for what `titrate run` starts, so that one inside it does not wait for the one outside
QUICK = set("""cd pushd popd echo printf export set unset true false test [ [[ sleep wait exit for done fi esac case } pwd ls dir
cat head tail less more grep egrep fgrep rg sed awk jq wc cut tr uniq sort basename dirname realpath readlink which where type date whoami
hostname uname id ps kill mkdir touch stat file jobs read set-location start-sleep get-location get-childitem get-content
select-object select-string where-object write-output write-host test-path get-date get-process get-command out-null
out-string format-table format-list measure-object""".split())
QUICK_GIT = {"status", "log", "diff", "show", "branch", "add", "rev-parse", "remote", "ls-files", "blame", "tag"}
PREFIX = set("sudo time nice env command exec timeout nohup do then else if while until ! {".split())
SHELLS = {"bash", "sh", "zsh", "dash", "pwsh", "powershell", "cmd"}
# a word, with its quoted parts, or what ends one command and starts the next
TOKEN = re.compile(r"""((?:"(?:\\.|[^"\\])*"|'[^']*'|\\.|[^\s"'\\;|&()])+)|([;\n|&()]+)""")


def settings_table() -> dict:
    table = load_settings().get("gate")
    return table if isinstance(table, dict) else {}


def enabled() -> bool:
    return settings_table().get("enabled") is True


def heavy_limit(total: float) -> int:
    """How many heavy commands may run at once: `heavy` in [gate], else by processors and memory."""
    chosen = settings_table().get("heavy")
    if isinstance(chosen, int) and not isinstance(chosen, bool) and 1 <= chosen <= 64:
        return chosen
    return max(1, min((os.cpu_count() or 1) // 4, int(total // (8 * pressure.GB))))


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:16]


def _segments(command: str) -> list[list[str]]:
    """The words of each command in a command line, without redirections, and with a hash for a here-document."""
    text = re.sub(r"\\\r?\n", " ", command[:MAX_COMMAND])
    text = re.sub(r"<<-?[ \t]*(['\"]?)(\w+)\1([^\n]*)\n(.*?)^[ \t]*\2[ \t]*$", lambda m: f" {_digest(m[4])} {m[3]}", text,
                  flags=re.S | re.M)
    segments, target = [[]], False
    for word, end in TOKEN.findall(re.sub(r"\d?>&\d|&>", " ", text)):
        if end:
            segments.append([])
        elif not target and not re.match(r"\d*[<>]", word):
            segments[-1].append(word)
        target = re.fullmatch(r"\d*[<>]+", word) is not None   # the file comes next
    return [words for words in segments if words and not words[0].startswith("#")]


def _name(word: str) -> str:
    return re.sub(r"\.(exe|cmd|bat|ps1)$", "", re.split(r"[\\/]", word.strip("\"'"))[-1].lower())


def _commands(command: str):
    """The words of each command, without what only starts it: `CI=1 timeout 60 npm test` and `bash -c "cd x; npm test"` both
    run `npm test`."""
    for words in _segments(command):
        while words:
            name = _name(words[0])
            if name in PREFIX:
                words = words[1:]
                while words and re.match(r"-|\d+(\.\d+)?[smhd]?$", words[0]):
                    words = words[1:]
            elif re.match(r"[A-Za-z_]\w*=", words[0]):
                words = words[1:]
            else:
                break
        flag = next((i for i, w in enumerate(words) if re.fullmatch(r"-\w*c|-command|/c", w, re.I)), None) if (
            words and name in SHELLS) else None
        if flag is not None:
            inner = " ".join(words[flag + 1:])
            yield from _commands(inner[1:-1] if inner[:1] in ("'", '"') and inner[-1:] == inner[:1] else inner)
        elif words:
            yield [words[0], *words[3:]] if name == "git" and words[1:2] == ["-C"] else words


def parts(command: str) -> list[str]:
    """What a command line runs, as hashes; empty when all of it is known to be quick. `cd x && npm test | tail` is only
    `npm test`. The first four words that are not options count, so `npm run build` is not `npm run lint`."""
    found = []
    for words in _commands(command):
        plain = [_name(words[0]), *(w.strip("\"'") for w in words[1:] if not w.startswith("-"))]
        quick = plain[0] in QUICK or (plain[0] == "git" and plain[1:2] and plain[1] in QUICK_GIT)
        if not quick or any("$(" in w or "`" in w for w in words):   # a quick command can still run another one inside it
            found.append(_digest(" ".join(plain[:4])))
    return found


def _waits_itself(command: str) -> bool:
    """Whether `titrate run` is in it, which waits for room and records the command on its own."""
    for words in _commands(command):
        names = [_name(w) for w in words if not w.startswith("-")]
        if ("titrate", "run") in zip(names, names[1:]):
            return True
    return False


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _load(path: Path) -> dict:
    """The state, or an empty one: what is lost is only what was learned, and who runs now is known again in minutes."""
    try:
        data = json.loads(path.read_bytes())
    except (OSError, ValueError):
        data = None
    data = data if isinstance(data, dict) else {}
    running, known, refused, allowed = (data.get(k) for k in ("running", "known", "refused", "allowed"))
    now = time.time()
    return {
        "running": {k: r for k, r in (running if isinstance(running, dict) else {}).items()
                    if isinstance(r, dict) and _number(r.get("started")) and _number(r.get("until")) and r["until"] > now},
        "known": {k: v for k, v in (known if isinstance(known, dict) else {}).items()
                  if isinstance(v, list) and len(v) == 3 and all(map(_number, v))},
        "refused": {k: v for k, v in (refused if isinstance(refused, dict) else {}).items()
                    if isinstance(v, list) and len(v) == 2 and all(map(_number, v)) and now - v[1] < 15 * 60},
        "allowed": {k: at for k, at in (allowed if isinstance(allowed, dict) else {}).items()
                    if _number(at) and abs(now - at) < ALLOWED_SECONDS},   # a clock may be set back a little
    }


@contextlib.contextmanager
def _state():
    """The shared state, or None when another process keeps the lock too long."""
    folder = config_dir() / "gate"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    deadline = time.monotonic() + LOCK_WAIT
    while True:
        with locks.file_lock(folder / "state.lock") as held:
            if held:
                data = _load(folder / "state.json")
                before = json.dumps(data)
                yield data
                if json.dumps(data) != before:
                    router.write_atomic(folder / "state.json", json.dumps(data), private=True)
                return
        if time.monotonic() >= deadline:
            yield None
            return
        time.sleep(0.02)


def _weight(data: dict, found: list[str]) -> str:
    """light, heavy or unknown, from how long it took before: the whole command line, or else each part of it."""
    def one(key: str) -> str:
        count, average, _ = data["known"].get(key, (0, 0, 0))
        return ("unknown" if not count else "heavy" if average >= HEAVY_SECONDS
                else "light" if average < LIGHT_SECONDS and count > 1 else "unknown")

    whole = one(_whole(found))
    each = {one(key) for key in found}
    return whole if whole != "unknown" else "heavy" if "heavy" in each else "light" if each == {"light"} else "unknown"


def _whole(found: list[str]) -> str:
    return found[0] if len(found) == 1 else _digest(" ".join(found))


def _heavy_running(data: dict, session: str = "") -> int:
    """Heavy commands running now. One nobody knows yet counts after a while, or at once in the background, where it is
    never timed; there it does not hold back its own session, which could be waiting for it to serve."""
    now = time.time()

    def counts(r: dict) -> bool:
        if r.get("weight") != "unknown":
            return r.get("weight") == "heavy"
        if r.get("background") is True:
            return not session or r.get("session") != session
        return now - r["started"] >= RUNNING_SECONDS

    return sum(map(counts, data["running"].values()))


def _obstacle(now: dict, running: int, busy: bool | None) -> str | None:
    """Why a command that is not quick should not start now, or "". `running` is how many heavy ones it would join, 0 for
    one that is not known to be heavy. None: it depends on the processors, which were not looked at."""
    if now["level"] == pressure.CRITICAL:
        return (f"this machine is very short of memory ({now['free'] / pressure.GB:.1f} of {now['total'] / pressure.GB:.0f} "
                "GB free)")
    if not running:
        return ""
    if running >= heavy_limit(now["total"]):
        return f"{running} heavy command{'s run' if running > 1 else ' runs'} on this machine already"
    if now["level"] == pressure.TIGHT:
        return "memory is short and another heavy command is running"
    return None if busy is None else "the processors are busy and another heavy command is running" if busy else ""


@dataclass
class Command:
    ident: str
    parts: list[str]
    seconds: float            # its entry ends after this long, whatever happens
    session: str = ""
    background: bool = False
    untimed: bool = False

    def record(self, data: dict, weight: str) -> None:
        now = time.time()
        if weight != "light" and not (self.untimed and weight == "unknown"):
            data["running"][self.ident] = {"started": now, "until": now + self.seconds, "weight": weight,
                                           "session": self.session, "background": self.background}


def _enter(command: Command, wait: float, waiting=None) -> str:
    """Record the command as running once there is room, and return "". Otherwise, after wait seconds, say why not."""
    deadline = time.monotonic() + wait
    busy, last = None, ""
    while True:
        now, why = pressure.memory(), ""   # measured before the lock is taken, so that nobody waits for it
        with _state() as data:
            if data is not None:
                weight = _weight(data, command.parts)
                joins = weight == "heavy" or (weight == "unknown" and command.background)
                why = "" if weight == "light" else _obstacle(now, _heavy_running(data, command.session) if joins else 0, busy)
                if why == "":
                    command.record(data, weight)
                    return ""
        if data is None:   # many commands start at once; past the deadline a broken lock must not stop the work
            if time.monotonic() >= deadline:
                return last   # "" unless there was no room when the state could last be read
            continue
        last = why or last
        if why is None:
            busy = pressure.cpu_busy()
            continue
        if time.monotonic() + STEP > deadline:
            return why
        if waiting:
            waiting(why)
            waiting = None
        time.sleep(STEP)
        busy = None


def _record_anyway(command: Command) -> None:
    with _state() as data:
        if data is not None:
            command.record(data, _weight(data, command.parts))


def _leave(ident: str, command: str, seconds: float | None, failed: bool, session: str = "") -> None:
    """The command ended; learn from how long it ran, when that is known. One that failed early says nothing."""
    found = parts(command)
    if not found:
        return
    with _state() as data:
        if data is None:
            return   # its entry runs out by itself
        data["running"].pop(ident, None)
        if session:   # it ran, so nobody has to decide about it any more
            data["refused"].pop(_refusal(session, found), None)
        if seconds is None or _untimed(command) or (failed and seconds < HEAVY_SECONDS):
            return
        key = _whole(found)
        count, average, _ = data["known"].get(key, (0, 0, 0))
        average = seconds if not count else 0.7 * average + 0.3 * seconds
        data["known"][key] = [min(count + 1, 1000), round(average, 2), int(time.time())]
        if len(data["known"]) > MAX_SHAPES:
            newest = sorted(data["known"].items(), key=lambda kv: kv[1][2], reverse=True)
            data["known"] = dict(newest[:MAX_SHAPES])


def _untimed(command: str) -> bool:
    """Whether it sleeps, or leaves something running behind it with `&`, so that how long it takes says nothing."""
    return re.search(r"\bsleep\b|[^\s&|;(>][ \t]*&(?=\s|\)|$)", command, re.I) is not None


def _refusal(session: str, found: list[str]) -> str:
    return _digest(f"{session}\n{_whole(found)}")


def held_back() -> list[dict]:
    """The commands refused often enough that the user may want to decide, newest last. What they are is not known here."""
    with _state() as data:
        found = [{"id": k, "count": int(v[0]), "at": v[1]} for k, v in data["refused"].items()
                 if v[0] >= ASK_AFTER and k not in data["allowed"]] if data else []
    return sorted(found, key=lambda r: r["at"])


def allow(ident: str) -> bool:
    """For the user: let a command that was held back start the next time its session tries it, once."""
    with _state() as data:
        if data is None or ident not in data["refused"]:
            return False
        data["allowed"][ident] = time.time()
        return True


def _was_allowed(session: str, found: list[str]) -> bool:
    key = _refusal(session, found)
    with _state() as data:
        if data is None or data["allowed"].pop(key, None) is None:
            return False
        data["refused"].pop(key, None)
        return True


def _refusals(session: str, found: list[str], refused: bool) -> int:
    """How often this session was refused this command lately, counting this time; forgotten once it may run."""
    key = _refusal(session, found)
    with _state() as data:
        if data is None:
            return 0
        if not refused:
            data["refused"].pop(key, None)
            return 0
        count = data["refused"].get(key, [0, 0])[0] + 1
        data["refused"][key] = [count, time.time()]
        return count


def _lifetime(limit, background: bool) -> float:
    """How long an entry lasts when no event ends it. A command cannot outlast its timeout; nothing tells when one in the
    background ends, so that gets five minutes."""
    if background:
        return 300
    if not _number(limit) or limit <= 0:
        chosen = os.environ.get("BASH_DEFAULT_TIMEOUT_MS", "")
        limit = int(chosen) if chosen.isdigit() else 120_000
    return min(limit / 1000, 3600) + 10


def claude_code(stdin_text: str) -> str:
    """Claude Code PreToolUse, PostToolUse and PostToolUseFailure hook for shell tools. Never raises; on any problem the
    command goes ahead."""
    try:
        data = json.loads(stdin_text)
        event, call, ident = data.get("hook_event_name"), data.get("tool_input"), data.get("tool_use_id")
        command = call.get("command") if isinstance(call, dict) else None
        if (event not in EVENTS or data.get("tool_name") not in SHELL_TOOLS or not isinstance(ident, str) or not ident
                or not isinstance(command, str) or not enabled()):
            return ""
        if _waits_itself(command):
            return ""
        background, session = call.get("run_in_background") is True, _digest(str(data.get("session_id") or ""))
        if event != "PreToolUse":
            if background:   # it has only just started
                _refusals(session, parts(command), False)
            else:
                took = data.get("duration_ms")
                _leave(ident, command, took / 1000 if _number(took) and took >= 0 else None, event != "PostToolUse", session)
            return ""
        found = parts(command)
        if not found:
            return ""
        entry = Command(ident, found, _lifetime(call.get("timeout"), background), session, background, _untimed(command))
        if _was_allowed(session, found):
            _record_anyway(entry)
            return ""
        why = _enter(entry, HOOK_WAIT)
        count = _refusals(session, found, bool(why))
        if not why:
            return ""
        if count > ASK_AFTER:
            _record_anyway(entry)   # nothing tells the gate what the user answered
            if count > 2 * ASK_AFTER:   # nobody is there to answer, as in `claude -p`
                return ""
            decision, reason = "ask", f"Titrate gate: {why}. The AI has tried this command {count} times. Run it anyway?"
        else:
            decision, reason = "deny", (
                f"Titrate gate: {why}, so this command was not started. Go on with work that needs no command, or wait about "
                f"{RETRY_SECONDS} seconds, then run the same command again. Do not look for a way around this.")
        return json.dumps({"hookSpecificOutput": {"hookEventName": event, "permissionDecision": decision,
                                                  "permissionDecisionReason": reason}})
    except Exception:
        return ""


def _batch(program: str, args: list[str]) -> str:
    """The command line for a .cmd or .bat file such as npm.cmd. cmd.exe reads it, and would take `^` out of
    `foo@^1.2.3` or run what follows an `&`; between quotes it does neither."""
    if any(c in a for a in args for c in '"%\r\n'):
        raise ValueError(f'{Path(program).name} is a batch file, and Windows cannot pass it an argument with a ", a % or a new line')
    quoted = []
    for a in args:
        slashes = len(a) - len(a.rstrip("\\"))
        quoted.append(a if re.fullmatch(r"[\w@./:\\+-]+", a) else f'"{a}{chr(92) * slashes}"')
    return f'"{os.environ.get("COMSPEC") or "cmd.exe"}" /d /s /c "{" ".join([chr(34) + program + chr(34), *quoted])}"'


def run(argv: list[str], wait: float | None) -> int:
    """`titrate run`: wait for room, run the command at low priority, and pass on its exit code."""
    program = shutil.which(argv[0])
    if program is None:
        print(f"titrate: {argv[0]} was not found", file=sys.stderr)
        return 127
    start: str | list[str] = [program, *argv[1:]]
    if os.name == "nt" and program.lower().endswith((".cmd", ".bat")):
        try:
            start = _batch(program, argv[1:])
        except ValueError as exc:
            print(f"titrate: {exc}", file=sys.stderr)
            return 2
    if wait is None:
        wait = AGENT_WAIT if os.environ.get("CLAUDECODE") else 600
    line = shlex.join(argv)
    entry = Command(secrets.token_hex(8), [] if os.environ.get(NESTED) else parts(line), 3 * BEAT, untimed=_untimed(line))

    def say(why: str) -> None:
        print(f"titrate: waiting for room to start, because {why}", file=sys.stderr, flush=True)

    if entry.parts:
        with contextlib.suppress(Exception):
            why = _enter(entry, wait, say)
            if why and pressure.memory()["level"] == pressure.CRITICAL:
                print(f"titrate: not started, because {why}", file=sys.stderr)
                return 75   # "try again later" in sysexits.h
            if why:
                _record_anyway(entry)
    options = {"creationflags": subprocess.BELOW_NORMAL_PRIORITY_CLASS} if os.name == "nt" else {}
    if os.name != "nt":
        with contextlib.suppress(OSError):
            os.nice(10)   # the command inherits it
    started, done = time.monotonic(), threading.Event()

    def beat() -> None:
        while not done.wait(BEAT):
            with contextlib.suppress(Exception), _state() as data:
                if data is not None and entry.ident in data["running"]:
                    data["running"][entry.ident]["until"] = time.time() + 3 * BEAT

    try:
        process = subprocess.Popen(start, env={**os.environ, NESTED: entry.ident}, **options)
    except OSError as exc:
        print(f"titrate: {argv[0]} could not be started: {exc}", file=sys.stderr)
        code = 126
    else:
        threading.Thread(target=beat, name="titrate-gate", daemon=True).start()
        code = None
    while code is None:
        try:
            code = process.wait()
        except KeyboardInterrupt:   # the command got it too, and decides how to end
            continue
    done.set()
    if entry.parts:
        with contextlib.suppress(Exception):
            _leave(entry.ident, line, time.monotonic() - started, code != 0)
    if os.name == "nt":
        return code - 2 ** 32 if code >= 2 ** 31 else code   # Python passes on a crash code only as a signed number
    return code if code >= 0 else 128 - code


def report() -> dict:
    """What `titrate gate status` and doctor show."""
    now = pressure.memory()
    with _state() as data:
        busy = _heavy_running(data) if data else 0
        known = len(data["known"]) if data else 0
    return {"level": now["level"], "free_gb": round(now["free"] / pressure.GB, 1), "total_gb": round(now["total"] / pressure.GB, 1),
            "heavy_running": busy, "heavy_limit": heavy_limit(now["total"]), "commands_known": known}


def describe(r: dict) -> str:
    return (f"memory {r['level']} ({r['free_gb']:g} of {r['total_gb']:g} GB free), {r['heavy_running']} of at most "
            f"{r['heavy_limit']} heavy commands running")
