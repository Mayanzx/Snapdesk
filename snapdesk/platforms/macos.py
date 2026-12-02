"""Implementação para macOS usando a API de Acessibilidade (via pyobjc).

Na primeira vez, o macOS pede permissão em
Ajustes do Sistema > Privacidade e Segurança > Acessibilidade.
Dê permissão ao app que roda o Snapdesk (Terminal, Python ou o próprio app).
"""

from __future__ import annotations

import subprocess

import AppKit
import ApplicationServices as AX
import Quartz

from ..model import Monitor, Rect, WindowInfo
from .base import Backend


def ensure_permission(prompt: bool = True) -> bool:
    opts = {AX.kAXTrustedCheckOptionPrompt: prompt}
    return bool(AX.AXIsProcessTrustedWithOptions(opts))


def _attr(elem, name):
    err, value = AX.AXUIElementCopyAttributeValue(elem, name, None)
    return value if err == 0 else None


def _point(value) -> tuple[float, float]:
    ok, p = AX.AXValueGetValue(value, AX.kAXValueCGPointType, None)
    return (p.x, p.y)


def _size(value) -> tuple[float, float]:
    ok, s = AX.AXValueGetValue(value, AX.kAXValueCGSizeType, None)
    return (s.width, s.height)


class MacBackend(Backend):
    """Coordenadas no padrão do app: origem no canto superior esquerdo do monitor principal,
    y crescendo para baixo (igual à API de Acessibilidade)."""

    def __init__(self) -> None:
        if not ensure_permission(prompt=True):
            raise PermissionError(
                "O Snapdesk precisa de permissão de Acessibilidade. Libere em Ajustes do Sistema > "
                "Privacidade e Segurança > Acessibilidade e abra o app de novo."
            )
        self._handles: dict[int, object] = {}
        self._next = 1

    # --- monitores ---
    def monitors(self) -> list[Monitor]:
        screens = AppKit.NSScreen.screens()
        primary_h = screens[0].frame().size.height  # o primeiro é sempre o principal

        def flip(f) -> Rect:
            left = int(f.origin.x)
            top = int(primary_h - (f.origin.y + f.size.height))
            return Rect(left, top, left + int(f.size.width), top + int(f.size.height))

        result = []
        for i, s in enumerate(screens):
            num = s.deviceDescription().get("NSScreenNumber")
            name = s.localizedName() if hasattr(s, "localizedName") else f"display-{num}"
            result.append(Monitor(f"{name} ({num})", flip(s.frame()), flip(s.visibleFrame()), i == 0))
        return result

    # --- janelas ---
    def windows(self) -> list[WindowInfo]:
        self._handles.clear()
        result: list[WindowInfo] = []
        ws = AppKit.NSWorkspace.sharedWorkspace()
        for app in ws.runningApplications():
            if app.activationPolicy() != AppKit.NSApplicationActivationPolicyRegular:
                continue
            url = app.bundleURL() or app.executableURL()
            if url is None:
                continue
            exe = url.path()
            ax_app = AX.AXUIElementCreateApplication(app.processIdentifier())
            for win in _attr(ax_app, AX.kAXWindowsAttribute) or []:
                if _attr(win, AX.kAXSubroleAttribute) != AX.kAXStandardWindowSubrole:
                    continue
                pos, size = _attr(win, AX.kAXPositionAttribute), _attr(win, AX.kAXSizeAttribute)
                if pos is None or size is None:
                    continue
                (x, y), (w, h) = _point(pos), _size(size)
                if _attr(win, AX.kAXMinimizedAttribute):
                    state = "minimized"
                elif _attr(win, "AXFullScreen"):
                    state = "maximized"
                else:
                    state = "normal"
                handle = self._next
                self._next += 1
                self._handles[handle] = win
                result.append(WindowInfo(handle, str(_attr(win, AX.kAXTitleAttribute) or ""), exe,
                                         Rect(int(x), int(y), int(x + w), int(y + h)), state))
        return result

    # --- mover ---
    def place(self, handle: int, rect: Rect, state: str) -> None:
        win = self._handles.get(handle)
        if win is None:
            return
        if _attr(win, AX.kAXMinimizedAttribute):
            AX.AXUIElementSetAttributeValue(win, AX.kAXMinimizedAttribute, False)
        if _attr(win, "AXFullScreen"):
            AX.AXUIElementSetAttributeValue(win, "AXFullScreen", False)
        pos = AX.AXValueCreate(AX.kAXValueCGPointType, Quartz.CGPoint(rect.left, rect.top))
        size = AX.AXValueCreate(AX.kAXValueCGSizeType, Quartz.CGSize(rect.width, rect.height))
        # tamanho, posição e tamanho de novo: evita que o macOS limite o tamanho ao trocar de monitor
        AX.AXUIElementSetAttributeValue(win, AX.kAXSizeAttribute, size)
        AX.AXUIElementSetAttributeValue(win, AX.kAXPositionAttribute, pos)
        AX.AXUIElementSetAttributeValue(win, AX.kAXSizeAttribute, size)
        # No Mac "maximizado" vira ocupar a área útil inteira (sem entrar em tela cheia),
        # o que o núcleo já calcula no retângulo. Minimizar:
        if state == "minimized":
            AX.AXUIElementSetAttributeValue(win, AX.kAXMinimizedAttribute, True)

    def launch(self, exe: str) -> None:
        if exe.endswith(".app"):
            subprocess.Popen(["open", "-a", exe])
        else:
            subprocess.Popen([exe], start_new_session=True)
