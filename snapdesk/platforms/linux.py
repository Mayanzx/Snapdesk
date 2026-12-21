"""Implementação para Linux com X11 (padrão EWMH, suportado por quase todos os gerenciadores de janela).

No Wayland, apps não podem mover janelas de outros apps por segurança. Apps que rodam via
XWayland ainda aparecem aqui, mas os apps nativos do Wayland não.
"""

from __future__ import annotations

import os
import subprocess
import time

from Xlib import X, Xatom, display, error
from Xlib.ext import randr
from Xlib.protocol import event

from ..model import Monitor, Rect, WindowInfo
from .base import Backend


def session_warning() -> str | None:
    if os.environ.get("XDG_SESSION_TYPE") == "wayland" or os.environ.get("WAYLAND_DISPLAY"):
        return ("Você está no Wayland: só janelas de apps rodando via XWayland podem ser movidas. "
                "Para suporte completo, entre numa sessão X11 (\"Xorg\") na tela de login.")
    return None


class LinuxX11Backend(Backend):
    can_pin = True

    def __init__(self) -> None:
        if not os.environ.get("DISPLAY"):
            raise RuntimeError("Nenhum servidor X11 encontrado (variável DISPLAY vazia). " + (session_warning() or ""))
        self.d = display.Display()
        self.root = self.d.screen().root
        self._atoms: dict[str, int] = {}

    def atom(self, name: str) -> int:
        if name not in self._atoms:
            self._atoms[name] = self.d.intern_atom(name)
        return self._atoms[name]

    def _prop(self, win, name: str, type_=X.AnyPropertyType):
        try:
            p = win.get_full_property(self.atom(name), type_)
        except error.XError:
            return None
        return p.value if p else None

    # --- monitores ---
    def monitors(self) -> list[Monitor]:
        work = self._prop(self.root, "_NET_WORKAREA")
        wa_all = Rect(work[0], work[1], work[0] + work[2], work[1] + work[3]) if work is not None and len(work) >= 4 else None

        result: list[Monitor] = []
        try:
            mons = randr.get_monitors(self.root, is_active=True).monitors
            for m in mons:
                name = self.d.get_atom_name(m.name) if m.name else f"monitor-{len(result)}"
                rect = Rect(m.x, m.y, m.x + m.width_in_pixels, m.y + m.height_in_pixels)
                result.append(Monitor(name, rect, self._intersect(rect, wa_all), bool(m.primary)))
        except Exception:  # noqa: BLE001 - sem RandR: um monitor só
            g = self.root.get_geometry()
            rect = Rect(0, 0, g.width, g.height)
            result.append(Monitor("default", rect, self._intersect(rect, wa_all), True))
        if result and not any(m.primary for m in result):
            result[0].primary = True
        return result

    @staticmethod
    def _intersect(a: Rect, b: Rect | None) -> Rect:
        if b is None:
            return a
        r = Rect(max(a.left, b.left), max(a.top, b.top), min(a.right, b.right), min(a.bottom, b.bottom))
        return r if r.width > 0 and r.height > 0 else a

    # --- janelas ---
    def _frame(self, win) -> tuple[int, int, int, int]:
        ext = self._prop(win, "_NET_FRAME_EXTENTS")
        return tuple(ext) if ext is not None and len(ext) == 4 else (0, 0, 0, 0)  # esq, dir, cima, baixo

    def _states(self, win) -> set[int]:
        v = self._prop(win, "_NET_WM_STATE", Xatom.ATOM)
        return set(v) if v is not None else set()

    def windows(self) -> list[WindowInfo]:
        ids = self._prop(self.root, "_NET_CLIENT_LIST") or []
        normal = self.atom("_NET_WM_WINDOW_TYPE_NORMAL")
        result: list[WindowInfo] = []
        for wid in ids:
            win = self.d.create_resource_object("window", wid)
            try:
                types = self._prop(win, "_NET_WM_WINDOW_TYPE", Xatom.ATOM)
                if types is not None and len(types) and normal not in types:
                    continue
                states = self._states(win)
                if self.atom("_NET_WM_STATE_SKIP_TASKBAR") in states:
                    continue
                title = self._prop(win, "_NET_WM_NAME")
                if isinstance(title, bytes):
                    title = title.decode("utf-8", "replace")
                if not title:
                    title = win.get_wm_name() or ""
                pid = self._prop(win, "_NET_WM_PID")
                exe = ""
                if pid is not None and len(pid):
                    try:
                        exe = os.readlink(f"/proc/{pid[0]}/exe")
                    except OSError:
                        pass
                if not exe:
                    continue
                g = win.get_geometry()
                pos = win.translate_coords(self.root, 0, 0)
                left, right, top, bottom = self._frame(win)
                x, y = -pos.x - left, -pos.y - top
                rect = Rect(x, y, x + g.width + left + right, y + g.height + top + bottom)
                if self.atom("_NET_WM_STATE_HIDDEN") in states:
                    state = "minimized"
                elif {self.atom("_NET_WM_STATE_MAXIMIZED_VERT"), self.atom("_NET_WM_STATE_MAXIMIZED_HORZ")} <= states:
                    state = "maximized"
                else:
                    state = "normal"
                result.append(WindowInfo(int(wid), str(title), exe, rect, state,
                                         self.atom("_NET_WM_STATE_ABOVE") in states))
            except error.XError:
                continue  # janela fechou no meio da leitura
        return result

    # --- mover ---
    def _client_msg(self, win, name: str, data: list[int]) -> None:
        data = (data + [0] * 5)[:5]
        ev = event.ClientMessage(window=win, client_type=self.atom(name), data=(32, data))
        self.root.send_event(ev, event_mask=X.SubstructureRedirectMask | X.SubstructureNotifyMask)

    def _set_maximized(self, win, on: bool) -> None:
        self._client_msg(win, "_NET_WM_STATE", [
            1 if on else 0, self.atom("_NET_WM_STATE_MAXIMIZED_VERT"), self.atom("_NET_WM_STATE_MAXIMIZED_HORZ"), 1,
        ])

    def place(self, handle: int, rect: Rect, state: str) -> None:
        win = self.d.create_resource_object("window", handle)
        self._set_maximized(win, False)
        # Restaura se estiver minimizada
        self._client_msg(win, "_NET_ACTIVE_WINDOW", [1, X.CurrentTime, 0])
        self.d.sync()
        time.sleep(0.05)
        left, right, top, bottom = self._frame(win)
        w = max(1, rect.width - left - right)
        h = max(1, rect.height - top - bottom)
        # _NET_MOVERESIZE_WINDOW: gravidade NorthWest (1) = x/y são do canto da moldura;
        # largura/altura são da área interna. Bits 8-11: x, y, largura e altura informados.
        flags = 1 | (1 << 8) | (1 << 9) | (1 << 10) | (1 << 11) | (2 << 12)
        self._client_msg(win, "_NET_MOVERESIZE_WINDOW", [flags, rect.left, rect.top, w, h])
        self.d.sync()
        if state == "maximized":
            time.sleep(0.05)
            self._set_maximized(win, True)
        elif state == "minimized":
            self._client_msg(win, "WM_CHANGE_STATE", [3])  # IconicState
        self.d.flush()

    def set_pinned(self, handle: int, pinned: bool) -> None:
        above = self.atom("_NET_WM_STATE_ABOVE")
        if above not in (self._prop(self.root, "_NET_SUPPORTED", Xatom.ATOM) or []):
            raise OSError("O gerenciador de janelas não permite fixar janelas por cima.")
        win = self.d.create_resource_object("window", handle)
        self._client_msg(win, "_NET_WM_STATE", [1 if pinned else 0, above, 0, 1])
        if pinned and self.atom("_NET_WM_STATE_HIDDEN") in self._states(win):
            self._client_msg(win, "_NET_ACTIVE_WINDOW", [1, X.CurrentTime, 0])
        self.d.sync()
        time.sleep(0.05)  # dá tempo de o gerenciador de janelas atualizar o estado que o menu vai ler

    def launch(self, exe: str) -> None:
        subprocess.Popen([exe], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
