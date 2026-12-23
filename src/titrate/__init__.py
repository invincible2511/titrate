"""Titrate: exactly enough context. Tested AI skills that load only when a task needs them."""


def __getattr__(name: str) -> str:
    # Looked up lazily: importlib.metadata costs over 100 ms, and the router hook runs on every request.
    if name == "__version__":
        from importlib.metadata import PackageNotFoundError, version

        try:
            return version("titrate-ai")
        except PackageNotFoundError:
            return "0.0.0+unknown"
    raise AttributeError(name)
