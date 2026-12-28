"""Finding and reading skills on request, for any AI tool. The MCP server is a thin layer over these functions."""

from __future__ import annotations

from pathlib import Path

from .router import candidates, load_index
from .skills import content_root, discover

TEXT_SUFFIXES = {".md", ".txt", ".yml", ".yaml"}
MAX_BYTES = 256 * 1024


class Catalog:
    """Skills and their router index, loaded once and reused for every request."""

    def __init__(self, root: Path | None = None, packs: list[str] | None = None) -> None:
        from .project import effective_packs

        self.mine = root is None   # the user's own skills join the bundled library, not a library given for testing
        self.root = root or content_root()
        self.packs = packs if packs is not None else effective_packs(Path.cwd(), self.root)
        self._key = ""
        self._refresh()

    def _refresh(self) -> None:
        """Reload when a skill was added, edited or removed since, so a long-running server sees your own at once."""
        from .match import fingerprint
        from .skills import mine_dir

        key = fingerprint(str(self.root), str(mine_dir()) if self.mine else None)
        if key != self._key:
            self.index = load_index(self.root, packs=self.packs, mine=self.mine)
            self.skills = {s.name: s for s in discover(self.root, self.mine)}
            self._key = key

    def find(self, request: str, limit: int = 3) -> list[dict]:
        limit = max(1, min(int(limit), 10))
        self._refresh()
        return [{"name": h.name, "summary": h.summary, "score": h.score} for h in candidates(self.index, request, limit)]

    def read(self, name: str, file: str = "") -> str:
        """A skill's SKILL.md, or one of its supporting files. Only files inside that skill's folder can be read."""
        self._refresh()
        skill = self.skills.get(name)
        if skill is None:
            raise LookupError(f"no skill named {name!r}; use find_skill to search")
        folder = skill.path.resolve()
        target = (folder / (file or "SKILL.md")).resolve()
        if not target.is_relative_to(folder) or target.suffix.lower() not in TEXT_SUFFIXES:
            raise PermissionError("only text files inside the skill's own folder can be read")
        if not target.is_file():
            raise LookupError(f"{name} has no file {file!r}; supporting files: {', '.join(self.files(name)) or 'none'}")
        if target.stat().st_size > MAX_BYTES:
            raise PermissionError(f"{file or 'SKILL.md'} is larger than {MAX_BYTES // 1024} KB")
        return target.read_text(encoding="utf-8")

    def files(self, name: str) -> list[str]:
        folder = self.skills[name].path.resolve()
        return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*")
                      if p.is_file() and p.name != "SKILL.md" and p.suffix.lower() in TEXT_SUFFIXES
                      and p.resolve().is_relative_to(folder))
