"""Lê e grava os layouts num arquivo JSON na pasta de configuração do usuário."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from .model import Layout


def config_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        return base / "Snapdesk"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Snapdesk"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "snapdesk"


class LayoutStore:
    def __init__(self, path: Path | None = None):
        self.path = path or config_dir() / "layouts.json"

    def _read(self) -> dict:
        if not self.path.exists():
            return {}
        return json.loads(self.path.read_text(encoding="utf-8"))

    def _write(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)

    def names(self) -> list[str]:
        return list(self._read().keys())

    def get(self, name: str) -> Layout | None:
        d = self._read().get(name)
        return Layout.from_dict(d) if d else None

    def save(self, layout: Layout) -> None:
        data = self._read()
        data[layout.name] = layout.to_dict()
        self._write(data)

    def delete(self, name: str) -> bool:
        data = self._read()
        if name not in data:
            return False
        del data[name]
        self._write(data)
        return True
