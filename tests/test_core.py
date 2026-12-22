"""Testes da lógica principal com um backend falso (rodam em qualquer sistema)."""

import tempfile
import unittest
from pathlib import Path

from snapdesk import core
from snapdesk.model import Monitor, Rect, WindowInfo
from snapdesk.platforms.base import Backend
from snapdesk.storage import LayoutStore


class FakeBackend(Backend):
    def __init__(self, monitors, windows):
        self._monitors = monitors
        self._windows = windows
        self.placed = {}
        self.launched = []

    def monitors(self):
        return self._monitors

    def windows(self):
        return self._windows

    def place(self, handle, rect, state):
        self.placed[handle] = (rect, state)

    def launch(self, exe):
        self.launched.append(exe)
        self._windows.append(WindowInfo(999, "Novo", exe, Rect(0, 0, 100, 100)))


FULLHD_A = Monitor("\\\\.\\DISPLAY1", Rect(0, 0, 1920, 1080), Rect(0, 0, 1920, 1040), True)
FULLHD_B = Monitor("\\\\.\\DISPLAY2", Rect(1920, 0, 3840, 1080), Rect(1920, 0, 3840, 1080))


class CoreTests(unittest.TestCase):
    def test_capture_and_restore_same_setup(self):
        wins = [
            WindowInfo(1, "Chrome", r"C:\chrome.exe", Rect(1920, 0, 2880, 1080)),
            WindowInfo(2, "VS Code", r"C:\code.exe", Rect(0, 0, 1920, 1040), "maximized"),
        ]
        b = FakeBackend([FULLHD_A, FULLHD_B], wins)
        layout = core.capture(b, "Trabalho")
        self.assertEqual(layout.windows[0].monitor_id, FULLHD_B.id)

        # Simula janelas fora do lugar com outros handles
        b2 = FakeBackend([FULLHD_A, FULLHD_B], [
            WindowInfo(10, "VS Code", r"C:\code.exe", Rect(5, 5, 50, 50)),
            WindowInfo(11, "Chrome", r"C:\chrome.exe", Rect(5, 5, 50, 50)),
        ])
        core.apply(b2, layout, log=lambda _: None)
        self.assertEqual(b2.placed[11][0], Rect(1920, 0, 2880, 1080))
        self.assertEqual(b2.placed[10], (Rect(0, 0, 1920, 1040), "maximized"))

    def test_missing_monitor_goes_to_primary(self):
        b = FakeBackend([FULLHD_A, FULLHD_B], [WindowInfo(1, "X", "x.exe", Rect(1920, 0, 2880, 540))])
        layout = core.capture(b, "L")
        b2 = FakeBackend([FULLHD_A], [WindowInfo(5, "X", "x.exe", Rect(0, 0, 10, 10))])
        core.apply(b2, layout, log=lambda _: None)
        self.assertEqual(b2.placed[5][0], Rect(0, 0, 960, 520))

    def test_launches_missing_app(self):
        b = FakeBackend([FULLHD_A], [WindowInfo(1, "Spotify", "spotify.exe", Rect(0, 0, 960, 1040))])
        layout = core.capture(b, "L")
        b2 = FakeBackend([FULLHD_A], [])
        core.apply(b2, layout, timeout=2, log=lambda _: None)
        self.assertEqual(b2.launched, ["spotify.exe"])
        self.assertEqual(b2.placed[999][0], Rect(0, 0, 960, 1040))

    def test_parse_urls(self):
        self.assertEqual(
            core.parse_urls("mail.google.com\n\n# comentário\nhttps://jira.x.com/a  http://b.com"),
            ["https://mail.google.com", "https://jira.x.com/a", "http://b.com"],
        )

    def test_opens_links(self):
        b = FakeBackend([FULLHD_A], [WindowInfo(1, "A", "a.exe", Rect(0, 0, 100, 100))])
        layout = core.capture(b, "L")
        layout.urls = ["https://mail.google.com", "https://jira.x.com"]
        opened = []
        core.apply(b, layout, open_url=opened.append, log=lambda _: None)
        self.assertEqual(opened, layout.urls)

    def test_browser_opened_by_link_is_reused(self):
        b = FakeBackend([FULLHD_A], [WindowInfo(1, "Chrome", "chrome.exe", Rect(0, 0, 960, 1040))])
        layout = core.capture(b, "L")
        layout.urls = ["https://mail.google.com"]
        b2 = FakeBackend([FULLHD_A], [])

        def open_url(url):  # simula o navegador abrindo uma janela com o link
            b2._windows.append(WindowInfo(50, "Gmail", "chrome.exe", Rect(5, 5, 10, 10)))

        core.apply(b2, layout, open_url=open_url, url_wait=2, log=lambda _: None)
        self.assertEqual(b2.launched, [])  # não abriu o Chrome de novo
        self.assertEqual(b2.placed[50][0], Rect(0, 0, 960, 1040))

    def test_same_title_wins_over_window_order(self):
        # "Fotos" não existe mais e não pode ficar com a janela "Notas", que tem a posição dela salva.
        saved = [WindowInfo(1, "Fotos", "explorer.exe", Rect(0, 0, 960, 1040)),
                 WindowInfo(2, "Notas", "explorer.exe", Rect(1920, 0, 2880, 1080))]
        layout = core.capture(FakeBackend([FULLHD_A, FULLHD_B], saved), "L")
        b = FakeBackend([FULLHD_A, FULLHD_B], [WindowInfo(8, "Notas", "explorer.exe", Rect(5, 5, 50, 50)),
                                               WindowInfo(9, "Outra", "explorer.exe", Rect(5, 5, 50, 50))])
        core.apply(b, layout, log=lambda _: None)
        self.assertEqual(b.placed[8][0], Rect(1920, 0, 2880, 1080))
        self.assertEqual(b.placed[9][0], Rect(0, 0, 960, 1040))

    def test_opening_second_window_keeps_first_in_place(self):
        saved = [WindowInfo(1, "A", "notas.exe", Rect(0, 0, 960, 1040)),
                 WindowInfo(2, "B", "notas.exe", Rect(1920, 0, 2880, 1080))]
        layout = core.capture(FakeBackend([FULLHD_A, FULLHD_B], saved), "L")
        b = FakeBackend([FULLHD_A, FULLHD_B], [WindowInfo(8, "A", "notas.exe", Rect(5, 5, 50, 50))])
        core.apply(b, layout, timeout=2, log=lambda _: None)
        self.assertEqual(b.placed[8][0], Rect(0, 0, 960, 1040))
        self.assertEqual(b.placed[999][0], Rect(1920, 0, 2880, 1080))

    def test_storage_roundtrip(self):
        b = FakeBackend([FULLHD_A], [WindowInfo(1, "A", "a.exe", Rect(0, 0, 100, 100))])
        layout = core.capture(b, "Jogos")
        layout.urls = ["https://twitch.tv"]
        with tempfile.TemporaryDirectory() as d:
            store = LayoutStore(Path(d) / "layouts.json")
            store.save(layout)
            self.assertEqual(store.names(), ["Jogos"])
            self.assertEqual(store.get("Jogos"), layout)
            self.assertTrue(store.delete("Jogos"))


if __name__ == "__main__":
    unittest.main()
