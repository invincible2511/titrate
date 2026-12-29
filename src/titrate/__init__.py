"""Titrate: skills, memory, teamwork and protection for your AI tools.

The memory is the titrate-second-brain package. Inside Titrate it goes by Titrate's names: its settings and notes are in
Titrate's own folder, and its messages name commands that exist here. They are set in this file because it runs before
anything else of Titrate can use the package.
"""

from second_brain import product as _names

_names.NAME, _names.TITLE = "titrate", "Titrate"
_names.COMMAND, _names.SERVE = "titrate memory", "titrate mcp"
_names.FOLDER, _names.SETTINGS, _names.PROJECT = "titrate", "titrate.toml", "titrate.toml"
_names.ON = False


def __getattr__(name: str) -> str:
    # Looked up lazily: importlib.metadata costs over 100 ms, and the router hook runs on every request.
    if name == "__version__":
        from pathlib import Path

        beside = [*Path(__file__).parent.parent.glob("titrate_ai-*.dist-info")]
        if len(beside) == 1:   # says the same as importlib.metadata, which takes a third of a second to load
            return beside[0].name.removeprefix("titrate_ai-").removesuffix(".dist-info")
        from importlib.metadata import PackageNotFoundError, version

        try:
            return version("titrate-ai")
        except PackageNotFoundError:
            return "0.0.0+unknown"
    raise AttributeError(name)
