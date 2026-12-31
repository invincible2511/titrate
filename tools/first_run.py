"""The first five minutes of a new user, on a clean computer: the one-line install, the guided setup, a new terminal, a
first hint, the MCP tools, an update and an uninstall.

    python tools/first_run.py [--package SPEC | --installed FOLDERS]

It types into a real terminal like a person and checks what the screen says. It installs Titrate and uv for the current
user and changes their settings, so it only runs in CI or a container, where it is told so with TITRATE_THROWAWAY=1.
Windows needs `pip install pywinpty`. --package is what to install instead of the released titrate-ai, such as a wheel.
--installed starts at the guided setup, for a titrate that Homebrew, npm or Scoop put in one of these folders.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

WIN, MAC = os.name == "nt", sys.platform == "darwin"
ROOT = Path(__file__).resolve().parent.parent
HOME = Path.home()
REQUEST = "I need to write a firm but polite email to my landlord about the broken heating"
SKILL = "drafting-difficult-emails"
failures: list[str] = []
folders: list[str] = []   # of --installed, in front of PATH


def check(ok: object, what: str) -> None:
    print(("PASS " if ok else "FAIL ") + what, flush=True)
    if not ok:
        failures.append(what)


def clean_env() -> dict[str, str]:
    """What a program started from the desktop gets: nothing of CI, and the PATH of a computer without uv."""
    if WIN:
        gone = re.compile(r"(?i)^(CI|GITHUB_.*|RUNNER_.*|PYTHON.*|VIRTUAL_ENV|UV_.*|NO_COLOR)$")
        env = {k: v for k, v in os.environ.items() if not gone.match(k)}
        return {**{k: v for k, v in env.items() if k.upper() != "PATH"}, "PATH": ";".join([*folders, registry_path()])}
    kept = {k: os.environ[k] for k in ("HOME", "USER", "LOGNAME", "TMPDIR") if k in os.environ}
    return {**kept, "PATH": ":".join([*folders, "/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"]), "TERM": "xterm-256color", "LANG": "en_US.UTF-8" if MAC else "C.UTF-8"}


def registry_path() -> str:
    """PATH as Windows builds it for a new terminal."""
    import winreg

    parts = []
    for root, key in ((winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
                      (winreg.HKEY_CURRENT_USER, "Environment")):
        try:
            with winreg.OpenKey(root, key) as handle:
                parts.append(winreg.ExpandEnvironmentStrings(winreg.QueryValueEx(handle, "Path")[0]))
        except FileNotFoundError:
            pass
    return ";".join(parts)


def shell(command: str) -> list[str]:
    """The command in a new terminal window of this system."""
    if WIN:
        return ["powershell.exe", "-NoLogo", "-NoProfile", "-Command", command]
    return ["zsh", "-lic", command] if MAC else ["bash", "-ic", command]


def plain(text: str) -> str:
    text = re.sub(r"\x1b\[(\d+)C", lambda m: " " * int(m[1]), text)   # Windows draws spaces by moving the cursor
    text = re.sub(r"\x1b\][^\x07\x1b]*(\x07|\x1b\\)|\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b[=>()][0-9A-B]?", "", text)
    return text.replace("\r\n", "\n").replace("\r", "\n")


class Terminal:
    def __init__(self, argv: list[str], env: dict[str, str]) -> None:
        if WIN:
            import queue
            import threading

            from winpty import PtyProcess

            self.process, self.chunks = PtyProcess.spawn(argv, dimensions=(50, 160), env=env, cwd=str(HOME)), queue.Queue()

            def pump() -> None:
                while True:
                    try:
                        self.chunks.put(self.process.read(65536))
                    except EOFError:
                        self.chunks.put(None)
                        return

            threading.Thread(target=pump, daemon=True).start()
            return
        import fcntl
        import pty
        import struct
        import termios

        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            os.chdir(HOME)
            os.execvpe(argv[0], argv, env)
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", 50, 160, 0, 0))

    def read(self, wait: float) -> str | None:
        """New text, "" when nothing came, None at the end."""
        if WIN:
            import queue

            try:
                return self.chunks.get(timeout=wait)
            except queue.Empty:
                return ""
        import select

        if not select.select([self.fd], [], [], wait)[0]:
            return ""
        try:
            return os.read(self.fd, 65536).decode("utf-8", "replace") or None
        except OSError:
            return None

    def type(self, keys: str) -> None:
        if WIN:
            self.process.write(keys)
        else:
            os.write(self.fd, keys.encode())

    def close(self) -> None:
        if WIN:
            self.process.close(force=True)
            return
        import signal

        os.close(self.fd)
        try:
            os.kill(self.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        os.waitpid(self.pid, 0)


def talk(command: str, answers: tuple[tuple[str, str], ...] = (), limit: float = 60) -> str:
    """Run a command in a new terminal; answer each question once its text is on the screen and the screen is still."""
    print(f"\n$ {command}", flush=True)
    terminal, waiting = Terminal(shell(command), clean_env()), list(answers)
    out, start, seen, last = "", time.monotonic(), 0, time.monotonic()
    while True:
        new = terminal.read(0.2)
        if new is None:
            break
        if new:
            out, last = out + new, time.monotonic()
            if "\x1b[6n" in new:
                terminal.type("\x1b[1;1R")
        elif waiting and waiting[0][0] in plain(out[seen:]) and time.monotonic() - last > 0.5:
            seen = len(out)
            terminal.type(waiting.pop(0)[1])
        if time.monotonic() - start > limit:
            out += "\n<< stopped by the test: no end in sight >>\n"
            break
    terminal.close()
    text = plain(out)
    lines = [line.rstrip() for line in text.split("\n")]   # without the frames of a progress animation
    lines = [line for i, line in enumerate(lines) if line and not re.match(r"[\u2800-\u28ff█░]", line) and line != lines[i - 1]]
    print("\n".join(f"  | {line}" for line in lines[-70:]))
    print(f"  ({time.monotonic() - start:.1f} s)", flush=True)
    if waiting:
        check(False, f"{command}: asked {waiting[0][0]!r}")
    return text


def feed(argv: list[str], text: str, limit: float = 60) -> str:
    """Start a program the way an AI tool does: without a shell, with text on its input."""
    return subprocess.run(argv, input=text, env=clean_env(), cwd=HOME, capture_output=True, text=True, encoding="utf-8", timeout=limit).stdout


def install_line(package: str | None) -> str:
    """The documented line, with the script of this checkout in place of the download."""
    if WIN:
        chosen = f"$env:TITRATE_FROM = '{package}'; " if package else ""
        return f"{chosen}powershell -ExecutionPolicy ByPass -c \"Get-Content -Raw '{ROOT / 'install.ps1'}' | iex\""
    chosen = f"TITRATE_FROM='{package}' " if package else ""
    return f"cat '{ROOT / 'install.sh'}' | {chosen}sh"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--package")
    parser.add_argument("--installed", default="")
    args = parser.parse_args()
    if os.environ.get("TITRATE_THROWAWAY") != "1":
        sys.exit("This installs programs and changes settings. Set TITRATE_THROWAWAY=1 on a computer you can throw away.")
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    folders.extend(filter(None, args.installed.split(os.pathsep)))
    start = time.monotonic()
    settings, cursor = HOME / ".claude" / "settings.json", HOME / ".cursor" / "mcp.json"
    mine = {"theme": "dark"}
    for folder in (settings.parent, cursor.parent):
        folder.mkdir(exist_ok=True)
    settings.write_text(json.dumps(mine), encoding="utf-8")

    unknown = ("; if (-not (Get-Command titrate -ErrorAction SilentlyContinue)) { 'NOT KNOWN HERE' }" if WIN else
               "; command -v titrate >/dev/null || echo 'NOT KNOWN HERE'")
    said = talk("titrate" if folders else install_line(args.package) + unknown, (("How would you like", "\r"), ("Go ahead?", "y\r")), limit=240)
    check("Done" in said, "the install line ends with a finished setup")
    if args.package:   # the words of a released version are not this checkout's
        check("+ annotated-types" not in said, "the install shows no list of Python packages")
        check("PreToolUse" not in said, "the setup speaks plain words, not hook names")
    if not folders:
        check(("Open a new terminal" in said) == ("NOT KNOWN HERE" in said), "the install says when a new terminal is needed, and only then")
    if "Done" not in said:
        return 1   # the rest needs it
    installed = time.monotonic() - start

    check(re.search(r"(?m)^titrate \d+\.\d+", talk("titrate --version")), "a new terminal finds titrate")
    check(SKILL in talk(f'titrate find "{REQUEST}"'), "titrate find picks the right skill")
    check("Connected to Claude Code" in talk("titrate", (("What would you like", "\x03"),), limit=30), "titrate shows the home screen")

    hooks = json.loads(settings.read_text(encoding="utf-8")).get("hooks", {})
    asked = [h for group in hooks.get("UserPromptSubmit", []) for h in group["hooks"]]
    event = json.dumps({"session_id": "first", "hook_event_name": "UserPromptSubmit", "cwd": str(HOME), "prompt": REQUEST})
    began = time.monotonic()
    hints = [feed([h["command"], *h.get("args", [])], event) for h in asked]
    check(any(SKILL in hint for hint in hints), f"Claude Code gets the hint ({time.monotonic() - began:.1f} s for {len(asked)} hooks)")

    server = (json.loads(cursor.read_text(encoding="utf-8")) if cursor.exists() else {}).get("mcpServers", {}).get("titrate")
    check(server, "Cursor is connected")
    if server:
        check({"find_skill", "get_skill", "memory_write"} <= mcp_tools([server["command"], *server["args"]]), "Cursor gets the MCP tools")

    if not args.package and not folders:
        said = talk("titrate update --yes", limit=120)
        check("Nothing newer was installed" in said or "is updated" in said, "titrate update works")
    check("no longer use Titrate" in talk("titrate uninstall --delete-data --yes"), "titrate uninstall says it is done")
    check(json.loads(settings.read_text(encoding="utf-8")) == mine, "uninstall leaves the settings of Claude Code as they were")
    if not folders:
        talk("uv tool uninstall titrate-ai")
        where = "Get-Command titrate -ErrorAction SilentlyContinue" if WIN else "command -v titrate"
        check(".local" not in talk(where), "the program is gone")

    print(f"\nInstall and setup {installed:.0f} s, all of it {time.monotonic() - start:.0f} s. {len(failures)} failed.")
    for what in failures:
        print(f"  FAIL {what}")
    return bool(failures)


def mcp_tools(argv: list[str]) -> set[str]:
    process = subprocess.Popen(argv, env=clean_env(), cwd=HOME, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8")
    import threading

    watchdog = threading.Timer(60, process.kill)
    watchdog.start()
    try:
        def send(**message: object) -> None:
            process.stdin.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
            process.stdin.flush()

        send(id=1, method="initialize", params={"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "first-run", "version": "1"}})
        process.stdout.readline()
        send(method="notifications/initialized")
        send(id=2, method="tools/list")
        return {tool["name"] for tool in json.loads(process.stdout.readline() or "{}").get("result", {}).get("tools", [])}
    finally:
        watchdog.cancel()
        process.kill()
        process.wait()


if __name__ == "__main__":
    sys.exit(main())
