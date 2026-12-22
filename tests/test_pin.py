"""Testes de fixar janelas por cima: o menu (com backend falso) e janelas reais no Windows e no X11."""

import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

if sys.platform != "win32":
    os.environ.setdefault("PYSTRAY_BACKEND", "dummy")  # o menu é testado sem precisar de bandeja

from snapdesk import core, tray
from snapdesk.model import Layout, Rect, WindowInfo
from snapdesk.platforms import get_backend
from snapdesk.storage import LayoutStore
from tests.test_core import FULLHD_A, FakeBackend

PIN_MENU = "Fixar janela por cima"


class PinBackend(FakeBackend):
    can_pin = True

    def set_pinned(self, handle, pinned):
        next(w for w in self._windows if w.handle == handle).pinned = pinned


class MenuTests(unittest.TestCase):
    def make_app(self, backend):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        with mock.patch.object(tray, "get_backend", return_value=backend), \
                mock.patch.object(tray, "LayoutStore", lambda: LayoutStore(Path(folder.name) / "layouts.json")):
            app = tray.TrayApp()
        app.notify = mock.Mock()
        if sys.platform != "win32":
            app.icon.update_menu = mock.Mock()  # o ícone "dummy" não implementa
        app._bg = lambda fn, *args: fn(*args)  # sem thread, para o teste ver o resultado na hora
        return app

    def pin_items(self, app):
        menu = next(i for i in app.icon.menu if i.text == PIN_MENU)
        return {i.text: i for i in menu.submenu}

    def test_click_pins_and_second_click_releases(self):
        app = self.make_app(PinBackend([FULLHD_A], [
            WindowInfo(1, "Chrome", "chrome.exe", Rect(0, 0, 9, 9)),
            WindowInfo(2, "Notas", "notas.exe", Rect(0, 0, 9, 9)),
        ]))
        self.assertFalse(self.pin_items(app)["Notas"].checked)
        self.pin_items(app)["Notas"](app.icon)
        self.assertTrue(self.pin_items(app)["Notas"].checked)
        self.assertFalse(self.pin_items(app)["Chrome"].checked)
        self.pin_items(app)["Notas"](app.icon)
        self.assertFalse(self.pin_items(app)["Notas"].checked)

    def test_refused_pin_is_reported(self):
        backend = PinBackend([FULLHD_A], [WindowInfo(1, "Admin", "admin.exe", Rect(0, 0, 9, 9))])
        backend.set_pinned = mock.Mock(side_effect=OSError("acesso negado"))
        app = self.make_app(backend)
        self.pin_items(app)["Admin"](app.icon)
        self.assertIn("Não consegui fixar", app.notify.call_args[0][0])

    def test_hidden_when_system_cannot_pin(self):
        app = self.make_app(FakeBackend([FULLHD_A], []))
        self.assertNotIn(PIN_MENU, [i.text for i in app.icon.menu])

    @unittest.skipUnless(sys.platform == "win32", "só no Windows o menu é remontado ao abrir")
    def test_right_click_lists_windows_opened_later(self):
        from pystray import _win32

        backend = PinBackend([FULLHD_A], [WindowInfo(7, "Primeira", "a.exe", Rect(0, 0, 9, 9))])
        app = self.make_app(backend)
        app.icon.update_menu()
        before = len(app.icon._menu_handle[1])
        backend._windows.append(WindowInfo(8, "Aberta depois", "b.exe", Rect(0, 0, 9, 9)))
        with mock.patch.object(_win32.win32, "TrackPopupMenuEx", return_value=0) as popup:
            app.icon._on_notify(0, _win32.win32.WM_RBUTTONUP)
        popup.assert_called_once()
        self.assertEqual(popup.call_args[0][0], app.icon._menu_handle[0])
        self.assertEqual(len(app.icon._menu_handle[1]), before + 1)


class LayoutPinTests(unittest.TestCase):
    def saved(self, *pinned):
        return core.capture(PinBackend([FULLHD_A], [
            WindowInfo(i, f"J{i}", f"{i}.exe", Rect(0, 0, 960, 1040), pinned=p) for i, p in enumerate(pinned)
        ]), "L")

    def current(self, *pinned):
        return PinBackend([FULLHD_A], [
            WindowInfo(i + 10, f"J{i}", f"{i}.exe", Rect(5, 5, 50, 50), pinned=p) for i, p in enumerate(pinned)
        ])

    def test_layout_pins_and_releases(self):
        layout = Layout.from_dict(self.saved(True, False, True).to_dict())
        b = self.current(False, True, True)
        b._windows.append(WindowInfo(50, "Fora do layout", "x.exe", Rect(0, 0, 9, 9), pinned=True))
        core.apply(b, layout, log=lambda _: None)
        self.assertEqual([w.pinned for w in b.windows()], [True, False, True, True])

    def test_app_opened_by_layout_is_pinned(self):
        b = self.current()
        core.apply(b, self.saved(True), timeout=2, log=lambda _: None)
        self.assertEqual([w.pinned for w in b.windows()], [True])

    def test_old_layout_leaves_pins_alone(self):
        data = self.saved(False).to_dict()
        del data["windows"][0]["pinned"]
        b = self.current(True)
        core.apply(b, Layout.from_dict(data), log=lambda _: None)
        self.assertTrue(b.windows()[0].pinned)

    def test_refused_pin_still_moves_window(self):
        b, log = self.current(False), []
        b.set_pinned = mock.Mock(side_effect=OSError("acesso negado"))
        core.apply(b, self.saved(True), log=log.append)
        self.assertEqual(b.placed[10][0], Rect(0, 0, 960, 1040))
        self.assertTrue(any("não consegui fixar" in m for m in log))


WINDOW = """
import sys, tkinter as tk
root = tk.Tk()
root.title(sys.argv[1])
root.geometry("400x300+200+200")
root.mainloop()
"""


@unittest.skipUnless(sys.platform == "win32" or (sys.platform.startswith("linux") and os.environ.get("DISPLAY")),
                     "precisa de uma área de trabalho Windows ou X11")
class RealWindowTests(unittest.TestCase):
    def open_window(self, title):
        # No X11 o Tk não informa o processo dono da janela, então usamos o xterm.
        cmd = [sys.executable, "-c", WINDOW, title] if sys.platform == "win32" else ["xterm", "-T", title, "-e", "sleep", "60"]
        proc = subprocess.Popen(cmd)
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        return self.wait_for(lambda: self.find(title)).handle

    def find(self, title):
        return next((w for w in self.backend.windows() if w.title == title), None)

    def wait_for(self, condition):
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            result = condition()
            if result:
                return result
            time.sleep(0.1)
        self.fail("tempo esgotado")

    def above(self, a, b):
        """A janela a está na frente da b?"""
        if sys.platform == "win32":
            order = [w.handle for w in self.backend.windows()]  # EnumWindows vai da frente para trás
        else:
            order = list(self.backend._prop(self.backend.root, "_NET_CLIENT_LIST_STACKING"))[::-1]
        return order.index(a) < order.index(b)

    def bring_to_front(self, handle):
        if sys.platform == "win32":
            from snapdesk.platforms import windows as w
            w.user32.SetWindowPos(handle, 0, 0, 0, 0, 0, w.SWP_NOMOVE | w.SWP_NOSIZE | w.SWP_NOACTIVATE)
        else:
            self.backend._client_msg(self.backend.d.create_resource_object("window", handle),
                                     "_NET_ACTIVE_WINDOW", [2, 0, 0])
            self.backend.d.sync()
        time.sleep(0.5)

    def test_pinned_window_stays_in_front(self):
        self.backend = get_backend()
        pinned, other = self.open_window("snapdesk-fixada"), self.open_window("snapdesk-outra")

        self.bring_to_front(other)
        self.assertTrue(self.above(other, pinned))

        self.backend.set_pinned(pinned, True)
        self.wait_for(lambda: self.find("snapdesk-fixada").pinned)
        self.bring_to_front(other)
        self.assertTrue(self.above(pinned, other))
        self.assertFalse(self.find("snapdesk-outra").pinned)

        # Aplicar um layout move a janela, mas não solta
        self.backend.place(pinned, Rect(250, 250, 700, 600), "normal")
        time.sleep(0.5)
        self.assertTrue(self.find("snapdesk-fixada").pinned)

        self.backend.set_pinned(pinned, False)
        self.wait_for(lambda: not self.find("snapdesk-fixada").pinned)
        self.bring_to_front(other)
        self.assertTrue(self.above(other, pinned))

    def test_layout_restores_position_and_pin(self):
        self.backend = get_backend()
        a, b = self.open_window("snapdesk-a"), self.open_window("snapdesk-b")
        self.backend.place(a, Rect(100, 120, 600, 520), "normal")
        self.backend.place(b, Rect(300, 200, 800, 600), "normal")
        self.backend.set_pinned(a, True)
        self.wait_for(lambda: self.find("snapdesk-a").pinned)
        time.sleep(0.5)
        before = {t: self.find(t).rect for t in ("snapdesk-a", "snapdesk-b")}
        layout = core.capture(self.backend, "L")
        layout.windows = [w for w in layout.windows if w.title in before]  # não mexe no resto da área de trabalho

        self.backend.set_pinned(a, False)
        self.backend.set_pinned(b, True)
        self.backend.place(a, Rect(500, 300, 900, 650), "normal")
        self.backend.place(b, Rect(50, 50, 450, 400), "normal")
        self.wait_for(lambda: self.find("snapdesk-b").pinned and not self.find("snapdesk-a").pinned)

        core.apply(self.backend, layout, launch_missing=False, log=lambda _: None)
        self.wait_for(lambda: self.find("snapdesk-a").pinned and not self.find("snapdesk-b").pinned)
        time.sleep(0.5)
        self.assertEqual({t: self.find(t).rect for t in before}, before)


if __name__ == "__main__":
    unittest.main()
