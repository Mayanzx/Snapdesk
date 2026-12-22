"""Abas do navegador dentro do layout, com um navegador falso."""

import unittest
from unittest import mock

from snapdesk import core
from snapdesk.model import Layout, Rect, WindowInfo
from snapdesk.platforms import browsers
from tests.test_core import FULLHD_A, FakeBackend

CHROME = r"C:\Chrome\chrome.exe"
FIREFOX = r"C:\Firefox\firefox.exe"
WORK = ["https://mail.google.com/", "https://jira.x.com/a"]
FUN = ["https://www.youtube.com/", "https://twitch.tv/"]


class FakeBrowser(FakeBackend):
    can_read_tabs = True

    def __init__(self, windows=()):
        """windows: lista de (handle, exe, rect, abas)."""
        super().__init__([FULLHD_A], [WindowInfo(h, "Aba", exe, rect) for h, exe, rect, _ in windows])
        self.tabs = {h: list(tabs) for h, _, _, tabs in windows}
        self.popups = set()
        self.opened = []
        self.restores = []  # janelas que o navegador reabre sozinho ao iniciar

    def browser_tabs(self, window):
        return self.tabs.get(window.handle, []), window.handle in self.popups

    def _open(self, exe, tabs):
        handle = self.next = getattr(self, "next", 100) + 1
        self.tabs[handle] = list(tabs)
        self._windows.append(WindowInfo(handle, "Aba", exe, Rect(5, 5, 50, 50)))

    def launch(self, exe):
        for tabs in self.restores or [[]]:  # sem sessão para restaurar, abre a página inicial
            self._open(exe, tabs)

    def is_blank_browser(self, window):
        return self.tabs[window.handle] == []

    def open_browser(self, exe, urls, popup=False):
        self.opened.append(list(urls))
        self._open(exe, urls)
        if popup and browsers.new_window_args(exe, urls, True)[0].startswith("--app="):
            self.popups.add(self.next)

    def close_window(self, handle):
        del self.tabs[handle]
        self._windows = [w for w in self._windows if w.handle != handle]

    def add_tabs(self, handle, exe, urls):
        self.tabs[handle] += urls


LEFT, RIGHT = Rect(0, 0, 960, 1040), Rect(960, 0, 1920, 1040)


def saved(exe=CHROME):
    return core.capture(FakeBrowser([(1, exe, LEFT, WORK), (2, exe, RIGHT, FUN)]), "L")


class FakeTime:
    """Relógio que só anda quando alguém espera, para os testes não demorarem."""
    now = 0.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def apply(backend, layout, **kw):
    log = []
    with mock.patch.object(core, "time", FakeTime()):
        core.apply(backend, layout, timeout=5, log=log.append, **kw)
    return log


class TabTests(unittest.TestCase):
    def test_each_window_keeps_its_tabs(self):
        layout = Layout.from_dict(saved().to_dict())
        self.assertEqual([w.tabs for w in layout.windows], [WORK, FUN])

    def test_popup_window_reopens_with_its_address(self):
        feed = "https://site.io/?popout=feed"
        for exe, popups in ((CHROME, 1), (FIREFOX, 0)):
            with self.subTest(exe=exe):
                source = FakeBrowser([(1, exe, LEFT, [feed]), (2, exe, RIGHT, [feed, *WORK])])
                source.popups = {1}
                layout = Layout.from_dict(core.capture(source, "L").to_dict())
                self.assertEqual([w.popup for w in layout.windows], [True, False])

                b = FakeBrowser()
                for _ in range(2):  # aplicar de novo não duplica
                    apply(b, layout)
                    self.assertEqual(sorted(b.tabs.values()), sorted([[feed], [feed, *WORK]]))
                    self.assertEqual(len(b.popups), popups)
                    for handle, tabs in b.tabs.items():
                        self.assertEqual(b.placed[handle][0], LEFT if tabs == [feed] else RIGHT)

    def test_popup_does_not_take_a_window_with_other_tabs(self):
        source = FakeBrowser([(1, CHROME, LEFT, WORK[:1])])
        source.popups = {1}
        b = FakeBrowser([(7, CHROME, RIGHT, WORK)])
        apply(b, core.capture(source, "L"))
        self.assertNotIn(7, b.placed)
        self.assertEqual(b.opened, [WORK[:1]])

    def test_old_layout_without_tabs_still_loads(self):
        d = saved().to_dict()
        for w in d["windows"]:
            del w["tabs"]
        self.assertEqual([w.tabs for w in Layout.from_dict(d).windows], [[], []])

    def test_closed_browser_reopens_each_window_with_its_tabs(self):
        b = FakeBrowser()
        apply(b, saved())
        self.assertEqual(sorted(b.tabs.values()), sorted([WORK, FUN]))
        for handle, tabs in b.tabs.items():
            self.assertEqual(b.placed[handle][0], LEFT if tabs == WORK else RIGHT)

    def test_applying_again_does_not_duplicate(self):
        # Janelas trocadas de lugar; os endereços podem variar em "www." e na barra final.
        b = FakeBrowser([(7, CHROME, LEFT, ["https://youtube.com", "https://twitch.tv/"]), (8, CHROME, RIGHT, WORK)])
        apply(b, saved())
        self.assertEqual(b.opened, [])
        self.assertEqual((b.placed[8][0], b.placed[7][0]), (LEFT, RIGHT))

    def test_missing_tab_goes_to_the_open_window(self):
        b = FakeBrowser([(7, CHROME, LEFT, FUN), (8, CHROME, LEFT, WORK[:1])])
        apply(b, saved())
        self.assertEqual(b.opened, [])
        self.assertEqual(b.tabs[8], WORK)

    def test_unrelated_window_is_left_alone(self):
        b = FakeBrowser([(7, CHROME, LEFT, ["https://banco.com/"])])
        apply(b, saved())
        self.assertEqual(b.opened, [WORK, FUN])
        self.assertNotIn(7, b.placed)
        self.assertEqual(b.tabs[7], ["https://banco.com/"])

    def test_browser_that_restores_last_session(self):
        b = FakeBrowser()
        b.restores = [["https://banco.com/"]]
        apply(b, saved())
        placed = {h: b.tabs[h] for h in b.placed}
        self.assertEqual(sorted(placed.values()), sorted([WORK, FUN]))

    def test_browser_that_restores_the_same_windows(self):
        b = FakeBrowser()
        b.restores = [WORK, FUN, ["https://banco.com/"]]
        apply(b, saved())
        self.assertEqual(b.opened, [])
        self.assertEqual(sorted(b.tabs.values()), sorted([WORK, FUN, ["https://banco.com/"]]))

    def test_blank_window_stays_if_nothing_else_opened(self):
        b = FakeBrowser()
        b.open_browser = mock.Mock(side_effect=OSError("sem acesso"))
        apply(b, saved())
        self.assertEqual(list(b.tabs.values()), [[]])

    def test_do_not_open_when_asked_not_to(self):
        b = FakeBrowser()
        apply(b, saved(), launch_missing=False)
        self.assertEqual(b.opened, [])

    def test_links_already_in_tabs_open_once(self):
        layout = saved()
        layout.urls = ["https://mail.google.com", "https://outro.com"]
        links = []
        apply(FakeBrowser(), layout, open_url=links.append)
        self.assertEqual(links, ["https://outro.com"])


class IgnoredAppTests(unittest.TestCase):
    CLAUDE = r"C:\Users\x\AppData\Local\AnthropicClaude\app-1.0\claude.exe"

    def test_claude_is_not_saved(self):
        b = FakeBackend([FULLHD_A], [WindowInfo(1, "Claude", self.CLAUDE, LEFT), WindowInfo(2, "A", "a.exe", LEFT)])
        self.assertEqual([w.exe for w in core.capture(b, "L").windows], ["a.exe"])

    def test_claude_in_old_layout_is_ignored(self):
        b = FakeBackend([FULLHD_A], [WindowInfo(1, "A", "a.exe", LEFT)])
        layout = core.capture(b, "L")
        layout.windows[0].exe = self.CLAUDE
        for windows in ([], [WindowInfo(1, "Claude", self.CLAUDE, RIGHT)]):
            b2 = FakeBackend([FULLHD_A], windows)
            apply(b2, layout)
            self.assertEqual((b2.placed, b2.launched), ({}, []))

    def test_names(self):
        self.assertTrue(core.ignored("/Applications/Claude.app"))
        self.assertFalse(core.ignored(r"C:\claude\chrome.exe"))


class BrowserRulesTests(unittest.TestCase):
    def test_full_address_comes_from_the_page(self):
        self.assertEqual(browsers.pick_url("python.org/about", "https://www.python.org/about/"),
                         "https://www.python.org/about/")
        self.assertIsNone(browsers.pick_url("example.com", "https://www.python.org/"))

    def test_guess(self):
        self.assertEqual(browsers.guess_url("x.com/a.pdf", "chrome-extension://abc/index.html"), "https://x.com/a.pdf")
        self.assertEqual(browsers.guess_url("localhost:3000/a", ""), "http://localhost:3000/a")
        self.assertIsNone(browsers.guess_url("como fazer bolo", ""))
        self.assertIsNone(browsers.guess_url("", "https://ntp.msn.com/edge/ntp"))

    def test_private_windows(self):
        for name in ("Example - Google Chrome (Incognito)", "Example - Google Chrome (Anônima)",
                     "Example - [InPrivate] - Microsoft Edge", "Exemplo — Mozilla Firefox (Navegação privativa)"):
            self.assertTrue(browsers.is_private(name), name)
        self.assertTrue(browsers.is_private("Example - Google Chrome", "", "Anônima"))
        self.assertTrue(browsers.is_private("Example - Opera", "Example - Opera (Particular)"))
        self.assertTrue(browsers.is_private("Example Domain - Brave", "", "You're Private"))
        self.assertFalse(browsers.is_private("Fotos - Private (jets) - Google Chrome", "Fotos - Private (jets) - Google Chrome", "Ana"))

    def test_new_window_args(self):
        self.assertEqual(browsers.new_window_args(FIREFOX, WORK), WORK)
        self.assertEqual(browsers.new_window_args(FIREFOX, WORK[:1]), ["-new-window", WORK[0]])
        self.assertEqual(browsers.new_window_args(CHROME, WORK), ["--new-window", *WORK])


if __name__ == "__main__":
    unittest.main()
