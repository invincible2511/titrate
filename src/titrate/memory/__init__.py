"""Memory: the user's own notes as Markdown files, searchable through a local SQLite FTS5 index. Off by default.

Began as knowledge-mcp (https://github.com/invincible2511/knowledge-mcp) and keeps its store format, so one store can
serve both. Nothing here is imported by the router hook. Entry points: api.Memory, api.import_notes, api.overview,
settings.load.
"""
