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
APP_MODE = CHROMIUM - {"opera.exe"}  # abrem uma janela sem abas com --app; o Opera ignora o link

UIA_TAB = 50018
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


def new_window_args(exe: str, urls: list[str], popup: bool = False) -> list[str]:
    """Argumentos para abrir uma janela nova com os links."""
    if popup and _name(exe) in APP_MODE:
        return [f"--app={urls[0]}"]
    if _name(exe) in FIREFOX:
        # Com dois links ou mais, o Firefox já abre uma janela nova; com um só, abriria uma aba.
        return ["-new-window", *urls] if len(urls) == 1 else list(urls)
    return ["--new-window", *urls]


def new_tab_args(exe: str, urls: list[str]) -> list[list[str]]:
    """Argumentos de cada chamada para abrir os links como abas na última janela usada."""
    if _name(exe) in FIREFOX:
        return [["-new-tab", u] for u in urls]
    return [list(urls)]


def is_private(title: str, accessible_name: str = "", profile_button: str = "") -> bool:
    """O título é o que aparece na barra de tarefas; o nome acessível é o que o leitor de tela fala."""
    if "[InPrivate]" in title:
        return True
    # O começo é o nome da página, que não conta.
    ends = [re.split(r" [-–—] ", name)[1:][-1:] for name in (title, accessible_name)]
    # Em qualquer idioma: "Página - Opera" tem o nome acessível "Página - Opera (Privada)".
    if accessible_name != title and ends[1] and re.search(r"\([^()]+\)$", ends[1][0]):
        return True
    return bool(PRIVATE.search(" ".join([*ends[0], *ends[1], profile_button])))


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
    if not address.strip():  # nova aba: a página inicial do Edge tem um endereço, mas não interessa
        return None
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

    def has_tab_strip(self, root) -> bool:
        """A janela tem barra de abas? As popups não têm."""
        found = root.FindAll(SCOPE_DESCENDANTS, self.uia.CreatePropertyCondition(UIA_CONTROL_TYPE, UIA_TAB))
        items = [found.GetElement(i) for i in range(found.Length)]
        return any(re.search(r"Tab(Container|Bar|Strip)", e.CurrentClassName or "")
                   or e.CurrentAutomationId == "tabbrowser-tabs" for e in items)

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

    def window_name(self, root) -> str:
        """Nome da janela para o leitor de tela no Chrome, Edge e Brave."""
        for name in ("BrowserRootView", "BraveBrowserRootView"):
            elem = root.FindFirst(SCOPE_DESCENDANTS, self.uia.CreatePropertyCondition(UIA_CLASS_NAME, name))
            if elem:
                return elem.CurrentName or ""
        return ""

    def accessible_name(self, root) -> str:
        elem = root.FindFirst(SCOPE_DESCENDANTS, self.uia.CreatePropertyCondition(UIA_CLASS_NAME, "RootView"))
        return (elem.CurrentName or "") if elem else ""

    def documents(self, root, every: bool) -> list[str]:
        """Endereços das páginas. No Firefox, as abas de trás também aparecem (every)."""
        cond = self.uia.CreatePropertyCondition(UIA_CONTROL_TYPE, UIA_DOCUMENT)
        if not every:
            return [self.value(root.FindFirst(SCOPE_DESCENDANTS, cond))]
        found = root.FindAll(SCOPE_DESCENDANTS, cond)
        return [self.value(found.GetElement(i)) for i in range(found.Length)]


def read_tabs(handle: int, exe: str) -> tuple[list[str], bool]:
    """Links das abas e se a janela é uma popup, sem barra de abas."""
    import comtypes

    # Cada thread precisa iniciar o COM. Não chamamos CoUninitialize: soltar um objeto depois dele
    # derruba o app, e o Windows já limpa tudo quando a thread termina.
    comtypes.CoInitialize()
    ui, firefox = _Automation(), _name(exe) in FIREFOX
    root = ui.root(handle)
    tabs = _wait_tabs(ui, root)
    if is_private(root.CurrentName or "", ui.accessible_name(root), ui.profile_button(root)):
        return [], False
    if tabs:
        return _read_tabs(ui, root, tabs, firefox), False
    url = _popup_url(ui, root, firefox)
    return ([url], True) if url else ([], False)


def is_blank(handle: int) -> bool:
    import comtypes

    comtypes.CoInitialize()
    ui = _Automation()
    root = ui.root(handle)
    if len(_wait_tabs(ui, root)) != 1:
        return False
    bar = ui.address_bar(root)
    return bool(bar) and not ui.value(bar).strip()


def _wait_tabs(ui: _Automation, root) -> list:
    # O navegador só monta essas informações quando alguém pede, então a primeira leitura pode vir vazia.
    deadline = time.monotonic() + 3.0
    while not (tabs := ui.tabs(root)) and time.monotonic() < deadline:
        time.sleep(0.2)
    return tabs


def _popup_url(ui: _Automation, root, firefox: bool) -> str | None:
    """Endereço de uma janela sem barra de abas. None se for anônima ou se as abas só não carregaram."""
    title = root.CurrentName or ""
    # Popup não tem o botão do perfil. No Chrome e no Brave, a anônima aparece como "Título (Anônima)".
    if ui.has_tab_strip(root) or ui.window_name(root).startswith(title + " ("):
        return None
    bar = ui.address_bar(root)
    address = ui.value(bar) if bar else ""
    documents = ui.documents(root, firefox)
    url = next((u for u in (pick_url(address, d) for d in documents) if u), None)
    if not url:  # janela de app instalado pelo navegador pode não ter barra de endereço
        url = guess_url(address or documents[0], documents[0]) if documents else guess_url(address, "")
    return url if _restorable(url) else None


def _read_tabs(ui: _Automation, root, tabs: list, firefox: bool) -> list[str]:
    bar = ui.address_bar(root)
    if not bar:
        return []

    selections = [ui.selection(t) for t in tabs]
    active = next((s for s in selections if s and s.CurrentIsSelected), None)
    urls: list[str] = []
    previous = ui.value(bar)
    try:
        for sel in selections:
            if sel is None:
                continue
            try:
                url = _tab_url(ui, root, bar, sel, previous, firefox)
                previous = ui.value(bar)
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


def _tab_url(ui: _Automation, root, bar, sel, previous: str, firefox: bool) -> str | None:
    """Troca para a aba e lê o endereço dela. previous é o que a barra mostrava antes da troca."""
    switched = not sel.CurrentIsSelected
    if switched:
        sel.Select()
    start = time.monotonic()
    while True:
        time.sleep(0.05)
        address, documents = ui.value(bar), ui.documents(root, firefox)
        if sel.CurrentIsSelected:
            url = next((u for u in (pick_url(address, d) for d in documents) if u), None)
            # A barra pode demorar a trocar. Se ela ainda mostra o endereço da aba anterior, espera um
            # pouco antes de aceitar que as duas abas têm mesmo o mesmo endereço.
            stale = switched and address == previous and time.monotonic() - start < 0.8
            if url and not stale:
                return url
        if time.monotonic() - start > 1.5:
            # No Firefox não dá para saber de qual aba é cada página, então vale só a barra.
            return guess_url(address, "" if firefox else documents[0])


def focus(handle: int) -> None:
    import comtypes

    comtypes.CoInitialize()
    _Automation().root(handle).SetFocus()
    time.sleep(0.3)
