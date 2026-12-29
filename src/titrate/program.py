"""How this Titrate was installed, and so how to update or remove the program itself."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
from contextlib import contextmanager
from pathlib import Path

from .install import INSTALL_COMMAND, lasting_command
from .look import mark, paint
from .router import which


def way() -> dict:
    """kind, and the commands that update and remove it; None where there is none to run for the user."""
    prefix = Path(sys.prefix)

    def by(kind: str, update: str | None, remove: str | None) -> dict:
        return {"kind": kind, "update": update, "remove": remove}

    if not any(p in ("site-packages", "dist-packages") for p in Path(__file__).parts):
        return by("source", None, None)
    if (prefix / "uv-receipt.toml").exists():
        return by("uv", "uv tool upgrade titrate-ai", "uv tool uninstall titrate-ai")
    if (prefix / "pipx_metadata.json").exists():
        return by("pipx", "pipx upgrade titrate-ai", "pipx uninstall titrate-ai")
    if "archive-v0" in prefix.parts:   # started by uvx: a launcher of another package manager, or once by hand
        launcher = lasting_command() or ""   # often a link into the folder that tells whose it is
        command = f"{launcher}\n{os.path.realpath(launcher) if launcher else ''}".replace("\\", "/").lower()
        folder = Path(launcher).parent
        if "/scoop/" in command or launcher and (folder.parent / "apps" / "titrate").is_dir():
            return by("scoop", "scoop update titrate", "scoop uninstall titrate")
        if any(p in command for p in ("/cellar/", "homebrew", "linuxbrew")):
            return by("homebrew", "brew upgrade titrate", "brew uninstall titrate")
        if "node_modules" in command or "/npm/" in command or launcher and (folder / "node_modules" / "titrate-ai").is_dir():
            return by("npm", "npm install -g titrate-ai@latest", "npm uninstall -g titrate-ai")
        return by("uvx", None, None)
    return by("pip", f'"{sys.executable}" -m pip install --upgrade titrate-ai',
              f'"{sys.executable}" -m pip uninstall titrate-ai')


def _run(command: str) -> int:
    import shlex

    first, *rest = shlex.split(command)
    exe = which(first) or shutil.which(first)
    if not exe:
        print(f"titrate: {first} was not found; run this yourself: {command}", file=sys.stderr)
        return 2
    try:
        return subprocess.run([exe, *rest], check=False).returncode
    except OSError as exc:
        print(f"titrate: could not start {first} ({exc}); run this yourself: {command}", file=sys.stderr)
        return 2


@contextmanager
def _out_of_the_way(kind: str):
    """Windows lets nobody replace a program while it runs, as this one does now, but lets it be moved."""
    moved, spare = [], ""
    try:
        if os.name == "nt" and kind == "uv":
            try:
                receipt = tomllib.loads((Path(sys.prefix) / "uv-receipt.toml").read_text(encoding="utf-8"))
                spare = tempfile.mkdtemp(prefix="titrate-old-")
                for i, entry in enumerate(receipt["tool"]["entrypoints"]):
                    exe, aside = Path(entry["install-path"]), Path(spare, f"{i}.exe")
                    os.rename(exe, aside)
                    moved.append((exe, aside))
            except (OSError, ValueError, KeyError, TypeError):
                pass   # the update may still work, and update() looks at what came of it
        yield
    finally:
        for exe, aside in moved:
            if not exe.exists():   # nothing newer was put there
                os.rename(aside, exe)
        if spare:
            shutil.rmtree(spare, ignore_errors=True)   # the copy that runs stays until the temporary files are cleared


def _installed() -> str:
    """The version on disk now, which this process, started before the update, cannot tell by itself."""
    code = "from importlib.metadata import version; print(version('titrate-ai'))"
    try:
        done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


def update(agree) -> int:
    """agree: asks the person whether to run a command, and answers True or False."""
    import titrate

    found, before = way(), titrate.__version__
    if found["kind"] == "source":
        print("This Titrate runs from its source folder. Update it with: git pull --recurse-submodules")
        return 0
    if found["kind"] == "uvx":
        print(f"This is a one-time run through uvx. Install Titrate for good with: {INSTALL_COMMAND}")
        return 0
    print(f"Titrate {before}, installed with {found['kind']}. This updates it: {paint(found['update'], 'bold')}", flush=True)
    if not agree():
        print("Nothing changed.")
        return 1
    with _out_of_the_way(found["kind"]):
        code, after = _run(found["update"]), ""
    if found["kind"] in ("uv", "pipx", "pip"):   # the others start another copy, which this one cannot look into
        after = _installed()
    if code:
        print(f"titrate: the update did not finish. Close your AI tools, which may be using Titrate now, then try again: "
              f"{found['update']}", file=sys.stderr)
        return 2
    if after and after == before:
        print(f"{mark('good')} You have the newest version, {before}.")
    else:
        print(f"{mark('good')} Titrate is updated{f' to {after}' if after else ''}. Restart your AI tools to use it.")
    return 0
