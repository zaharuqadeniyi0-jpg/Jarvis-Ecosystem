from __future__ import annotations
import os
from pathlib import Path
from typing import Any

class Workspace:
    """Read-only workspace tools constrained to one configured directory."""
    def __init__(self, root: str | Path | None = None):
        self.root = Path(root or os.environ.get("JARVIS_WORKSPACE", "~/JARVIS-Workspace")).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _resolve(self, relative_path: str) -> Path:
        if not relative_path or Path(relative_path).is_absolute():
            raise ValueError("Use a non-empty relative workspace path")
        candidate = (self.root / relative_path).resolve()
        if not candidate.is_relative_to(self.root):
            raise ValueError("Path escapes the configured workspace")
        return candidate

    def list_files(self, path: str = ".") -> list[dict[str, Any]]:
        directory = self.root if path == "." else self._resolve(path)
        if not directory.exists() or not directory.is_dir():
            raise ValueError("Workspace directory does not exist")
        items=[]
        for child in sorted(directory.iterdir(), key=lambda p:p.name.lower()):
            if child.name.startswith("."):
                continue
            resolved=child.resolve()
            if not resolved.is_relative_to(self.root):
                continue
            items.append({"name":child.name,"path":str(child.relative_to(self.root)).replace("\\","/"),"type":"directory" if child.is_dir() else "file"})
            if len(items)>=200: break
        return items

    def read_file(self, path: str) -> dict[str, Any]:
        target=self._resolve(path)
        if not target.exists() or not target.is_file():
            raise ValueError("Workspace file does not exist")
        if target.stat().st_size>200_000:
            raise ValueError("File exceeds the 200 KB read limit")
        try: content=target.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc: raise ValueError("Only UTF-8 text files can be read") from exc
        return {"path":str(target.relative_to(self.root)).replace("\\","/"),"content":content,"bytes":target.stat().st_size}
