"""Interface comum que cada sistema (Windows, macOS, Linux) implementa."""

from __future__ import annotations

from abc import ABC, abstractmethod

from ..model import Monitor, Rect, WindowInfo


class Backend(ABC):
    can_pin = False  # o sistema permite fixar janelas de outros apps por cima?
    can_read_tabs = False  # dá para ler as abas dos navegadores?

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

    def browser_tabs(self, window: WindowInfo) -> tuple[list[str], bool]:
        """Links das abas abertas na janela, em ordem, e se ela é uma popup (sem barra de abas).

        A lista vem vazia se a janela não for de um navegador ou for anônima.
        """
        return [], False

    def open_browser(self, exe: str, urls: list[str], popup: bool = False) -> None:
        """Abre uma janela nova do navegador com os links. Popup: sem barra de abas, se o navegador permitir."""
        raise NotImplementedError

    def is_blank_browser(self, window: WindowInfo) -> bool:
        """A janela tem só uma aba, e ela é a página inicial vazia do navegador?"""
        return False

    def close_window(self, handle: int) -> None:
        """Pede para a janela fechar, como o botão X."""
        raise NotImplementedError

    def add_tabs(self, handle: int, exe: str, urls: list[str]) -> None:
        """Abre os links como abas numa janela do navegador que já está aberta."""
        raise NotImplementedError

    def set_pinned(self, handle: int, pinned: bool) -> None:
        """Fixa a janela por cima das demais, ou solta. Lança OSError se o sistema recusar."""
        raise NotImplementedError
