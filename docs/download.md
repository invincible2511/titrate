---
title: "Download Titrate for Windows, macOS and Linux"
description: "Download the latest Titrate release, or install it with one line, uv, pip or npm on Windows, macOS, Linux and WSL. Free, with no account."
---

# Download Titrate

The latest version is **{{ version }}**, released on {{ date }}. [What is new](project/changelog.md)

## Install it

=== "Windows"

    Paste this into PowerShell. It installs [uv](https://docs.astral.sh/uv/) if you do not have it, then Titrate, then starts the guided setup.

    ```powershell
    powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/invincible2511/titrate/main/install.ps1 | iex"
    ```

=== "macOS, Linux, WSL"

    Paste this into a terminal. It installs [uv](https://docs.astral.sh/uv/) if you do not have it, then Titrate, then starts the guided setup.

    ```bash
    curl -LsSf https://raw.githubusercontent.com/invincible2511/titrate/main/install.sh | sh
    ```

=== "uv"

    ```bash
    uv tool install titrate-ai
    ```

=== "pipx or pip"

    Needs Python 3.11 or newer.

    ```bash
    pipx install titrate-ai    # keeps Titrate apart from your other Python programs
    pip install titrate-ai     # inside a virtual environment, or on Windows
    ```

    On macOS and newer Linux systems, `pip` on its own stops with `externally-managed-environment`. Use [pipx](https://pipx.pypa.io/), uv or the line for your system.

=== "Homebrew"

    ```bash
    brew install invincible2511/titrate/titrate
    ```

=== "Scoop"

    ```powershell
    scoop bucket add titrate https://github.com/invincible2511/scoop-titrate
    scoop install titrate
    ```

=== "npm"

    Starts the guided setup. It needs Node.js 18 or newer and [uv](https://docs.astral.sh/uv/).

    ```bash
    npx titrate-ai
    ```

[Get started](get-started.md) goes on from here. Working in VS Code? The [Titrate extension](https://marketplace.visualstudio.com/items?itemName=invincible2511.titrate) shows your AI sessions beside your code.

## Files of this release

{{ files }}

To install from a downloaded file, give its path instead of the name: `uv tool install "./titrate_ai-{{ version }}-py3-none-any.whl"`.

Every release is also on [GitHub](https://github.com/invincible2511/titrate/releases), [PyPI](https://pypi.org/project/titrate-ai/) and [npm](https://www.npmjs.com/package/titrate-ai).

## Only the skills

Each skill can also be downloaded as a zip file for Claude.ai, or copied as a prompt for any chat assistant, from the [AI Skills Library](https://invincible2511.github.io/ai-skills-library/pick/).
