"""Lê e abre as abas dos navegadores no Windows.

Usa a UI Automation, a API de acessibilidade do Windows (a mesma dos leitores de tela), porque ela
funciona sem extensão e sem mexer nos arquivos do navegador. Ela só mostra o endereço da aba que está
na frente, então a leitura passa por todas as abas e volta para a que estava aberta.
"""

from __future__ import annotations

import re
import time

CHROMIUM = {"chrome.exe", "msedge.exe", "brave.exe", "opera.exe"}
FIREFOX = {"firefox.exe"}

UIA_TAB_ITEM = 50019
UIA_DOCUMENT = 50030
UIA_CONTROL_TYPE = 30003
UIA_AUTOMATION_ID = 30011
UIA_CLASS_NAME = 30012
UIA_VALUE_PATTERN = 10002
UIA_SELECTION_ITEM_PATTERN = 10010
SCOPE_DESCENDANTS = 4

# "Anônima", "InPrivate" etc. aparecem no fim do título ou no botão do perfil, no idioma do navegador.
PRIVATE = re.compile(r"inc[oó]gnit|an[oôó]nim|priv[aée]", re.I)


def _name(exe: str) -> str:
    return exe.replace("/", "\\").rsplit("\\", 1)[-1].lower()


def is_browser(exe: str) -> bool:
    return _name(exe) in CHROMIUM | FIREFOX


def new_window_args(exe: str, urls: list[str]) -> tuple[list[str], list[str]]:
    """Argumentos para abrir uma janela nova e os links que precisam ser abertos depois."""
    if _name(exe) in FIREFOX:
        return ["-new-window", urls[0]], urls[1:]
    return ["--new-window", *urls], []


def is_private(window_name: str, profile_button: str = "") -> bool:
    # O começo do título é o nome da página, que não conta.
    end = re.split(r" [-–—] ", window_name)[1:][-1:]
    return "[InPrivate]" in window_name or bool(PRIVATE.search(" ".join([*end, profile_button])))


def _key(url: str) -> str:
    return url.split("://", 1)[-1].removeprefix("www.").rstrip("/")


def pick_url(address: str, document: str) -> str | None:
    """Junta o que a barra de endereço mostra com o endereço da página. None se ainda não batem.

    A barra pode esconder o "https://" e o "www.", então vale o endereço da página, que é completo.
    """
    if document and address and _key(address) == _key(document):
        return document
    return None


def guess_url(address: str, document: str) -> str | None:
    """Melhor palpite quando a página não informa o endereço (ex.: PDF ou página com erro)."""
    if re.match(r"(https?|file)://", document):
        return document
    if "://" in address:
        return address
    if re.match(r"(localhost|127\.0\.0\.1)([:/]|$)", address):
        return "http://" + address
    if re.match(r"[^\s/]+\.[^\s/]+(/\S*)?$", address):
        return "https://" + address
    return None


def _restorable(url: str | None) -> bool:
    return bool(url and re.match(r"(https?|file)://", url))


class _Automation:
    def __init__(self) -> None:
        import comtypes.client

        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as api

        self.api = api
        self.uia = comtypes.client.CreateObject(api.CUIAutomation, interface=api.IUIAutomation)

    def root(self, handle: int):
        return self.uia.ElementFromHandle(handle)

    def _pattern(self, elem, pattern_id: int, interface):
        p = elem.GetCurrentPattern(pattern_id)
        return p.QueryInterface(interface) if p else None

    def value(self, elem) -> str:
        p = self._pattern(elem, UIA_VALUE_PATTERN, self.api.IUIAutomationValuePattern) if elem else None
        return (p.CurrentValue or "") if p else ""

    def selection(self, elem):
        return self._pattern(elem, UIA_SELECTION_ITEM_PATTERN, self.api.IUIAutomationSelectionItemPattern)

    def tabs(self, root) -> list:
        found = root.FindAll(SCOPE_DESCENDANTS, self.uia.CreatePropertyCondition(UIA_CONTROL_TYPE, UIA_TAB_ITEM))
        items = [found.GetElement(i) for i in range(found.Length)]
        # Sites também podem ter abas próprias dentro da página; ficamos só com as do navegador.
        return [e for e in items if re.fullmatch(r"\w*Tab(View\w*)?", e.CurrentClassName or "")
                and (e.CurrentAutomationId or "").startswith("view_")
                or "tabbrowser-tab" in (e.CurrentClassName or "").split()]

    def address_bar(self, root):
        for prop, value in ((UIA_CLASS_NAME, "OmniboxViewViews"), (UIA_CLASS_NAME, "BraveOmniboxViewViews"),
                            (UIA_CLASS_NAME, "AddressTextfieldView"),  # Opera
                            (UIA_AUTOMATION_ID, "urlbar-input")):
            elem = root.FindFirst(SCOPE_DESCENDANTS, self.uia.CreatePropertyCondition(prop, value))
            if elem:
                return elem
        return None

    def profile_button(self, root) -> str:
        for name in ("AvatarToolbarButton", "EdgeAvatarToolbarButton", "BraveAvatarToolbarButton"):
            elem = root.FindFirst(SCOPE_DESCENDANTS, self.uia.CreatePropertyCondition(UIA_CLASS_NAME, name))
            if elem:
                return elem.CurrentName or ""
        return ""

    def document(self, root) -> str:
        return self.value(root.FindFirst(
            SCOPE_DESCENDANTS, self.uia.CreatePropertyCondition(UIA_CONTROL_TYPE, UIA_DOCUMENT)))


def read_tabs(handle: int, exe: str) -> list[str]:
    import comtypes

    # Cada thread precisa iniciar o COM. Não chamamos CoUninitialize: soltar um objeto depois dele
    # derruba o app, e o Windows já limpa tudo quando a thread termina.
    comtypes.CoInitialize()
    return _read_tabs(_Automation(), handle)


def _read_tabs(ui: _Automation, handle: int) -> list[str]:
    root = ui.root(handle)
    # O navegador só monta essas informações quando alguém pede, então a primeira leitura pode vir vazia.
    deadline = time.monotonic() + 3.0
    while not (tabs := ui.tabs(root)) and time.monotonic() < deadline:
        time.sleep(0.2)
    if not tabs or is_private(root.CurrentName or "", ui.profile_button(root)):
        return []
    bar = ui.address_bar(root)
    if not bar:
        return []

    selections = [ui.selection(t) for t in tabs]
    active = next((s for s in selections if s and s.CurrentIsSelected), None)
    urls: list[str] = []
    try:
        for sel in selections:
            if sel is None:
                continue
            try:
                url = _tab_url(ui, root, bar, sel)
            except Exception:  # noqa: BLE001 - aba fechada no meio da leitura
                continue
            if _restorable(url):
                urls.append(url)
    finally:
        if active:
            try:
                active.Select()
            except Exception:  # noqa: BLE001
                pass
    return urls


def _tab_url(ui: _Automation, root, bar, sel) -> str | None:
    if not sel.CurrentIsSelected:
        sel.Select()
    deadline = time.monotonic() + 1.5
    while True:
        time.sleep(0.05)
        address, document = ui.value(bar), ui.document(root)
        if sel.CurrentIsSelected:
            url = pick_url(address, document)
            if url:
                return url
        if time.monotonic() > deadline:
            return guess_url(address, document)


def focus(handle: int) -> None:
    import comtypes

    comtypes.CoInitialize()
    _Automation().root(handle).SetFocus()
    time.sleep(0.3)
