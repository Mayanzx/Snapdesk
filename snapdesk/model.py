"""Estruturas de dados usadas em todo o app."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class Rect:
    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top

    def center(self) -> tuple[int, int]:
        return (self.left + self.right) // 2, (self.top + self.bottom) // 2

    def contains(self, x: int, y: int) -> bool:
        return self.left <= x < self.right and self.top <= y < self.bottom


@dataclass
class Monitor:
    id: str               # nome do dispositivo, ex.: \\.\DISPLAY1
    rect: Rect            # área total do monitor
    work_area: Rect       # área sem a barra de tarefas
    primary: bool = False


@dataclass
class WindowInfo:
    """Uma janela aberta agora no sistema."""
    handle: int
    title: str
    exe: str              # caminho completo do executável
    rect: Rect
    state: str = "normal"  # normal | maximized | minimized
    pinned: bool = False   # sempre por cima das demais


@dataclass
class WindowEntry:
    """Uma janela salva dentro de um layout."""
    exe: str
    title: str
    monitor_id: str
    # posição relativa à área útil do monitor, de 0.0 a 1.0
    x: float
    y: float
    w: float
    h: float
    state: str = "normal"
    launch: bool = True   # abrir o app se ele não estiver aberto
    tabs: list[str] = field(default_factory=list)  # links das abas, se for um navegador
    pinned: bool | None = None  # fixada por cima; None = não foi salvo, então não mexe
    popup: bool = False  # janela do navegador sem barra de abas; o endereço dela fica em tabs


@dataclass
class Layout:
    name: str
    monitors: list[Monitor]
    windows: list[WindowEntry]
    created_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    urls: list[str] = field(default_factory=list)  # links abertos no navegador padrão

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict[str, Any]) -> "Layout":
        monitors = [
            Monitor(m["id"], Rect(**m["rect"]), Rect(**m["work_area"]), m.get("primary", False))
            for m in d["monitors"]
        ]
        windows = [WindowEntry(**w) for w in d["windows"]]
        return Layout(d["name"], monitors, windows, d.get("created_at", ""), list(d.get("urls", [])))
