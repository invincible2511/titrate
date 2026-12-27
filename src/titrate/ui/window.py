"""Opens the dashboard in a window of its own when Chrome or Edge is here, and otherwise in the usual browser."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

NAMES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "microsoft-edge-stable",
         "brave-browser")
WINDOWS = ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe")
MACOS = ("Google Chrome.app/Contents/MacOS/Google Chrome", "Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
         "Chromium.app/Contents/MacOS/Chromium")


def in_wsl() -> bool:
    return sys.platform == "linux" and bool(os.environ.get("WSL_DISTRO_NAME"))


def app_browser() -> str | None:
    """A browser that can show one page as an app, without tabs or an address bar."""
    if os.name == "nt":
        roots = [os.environ.get(v) for v in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
        places = [Path(root, name) for name in WINDOWS for root in roots if root]
    elif sys.platform == "darwin":
        places = [Path(root, name) for name in MACOS for root in ("/Applications", Path.home() / "Applications")]
    elif in_wsl():   # a page in WSL opens in the browser of Windows, which reaches the same address
        places = [Path("/mnt/c", root, name) for name in WINDOWS for root in ("Program Files", "Program Files (x86)")]
    else:
        return next(filter(None, map(shutil.which, NAMES)), None) if os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY") else None
    return next((str(p) for p in places if p.is_file()), None)


def show(address: str, app: bool = True) -> bool:
    """Open the page; False when no browser could be started."""
    browser = app_browser() if app or in_wsl() else None
    if browser:
        if in_wsl():
            time.sleep(1)   # Windows finds a new port in WSL after about half a second
        try:
            subprocess.Popen([browser, f"--app={address}" if app else address], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=os.name != "nt")
            return True
        except OSError:
            pass
    try:
        return webbrowser.open(address)
    except webbrowser.Error:
        return False
