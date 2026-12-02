"""Interface comum que cada sistema (Windows, macOS, Linux) implementa."""

from __future__ import annotations

from abc import ABC, abstractmethod

from ..model import Monitor, Rect, WindowInfo


class Backend(ABC):
    @abstractmethod
    def monitors(self) -> list[Monitor]:
        """Lista os monitores conectados."""

    @abstractmethod
    def windows(self) -> list[WindowInfo]:
        """Lista as janelas 'de verdade' abertas (ignora barra de tarefas, popups etc.)."""

    @abstractmethod
    def place(self, handle: int, rect: Rect, state: str) -> None:
        """Move/redimensiona a janela e aplica o estado (normal, maximized, minimized)."""

    @abstractmethod
    def launch(self, exe: str) -> None:
        """Abre um aplicativo."""
