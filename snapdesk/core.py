"""Lógica principal: capturar o layout atual e aplicar um layout salvo.

Não depende de sistema operacional: usa apenas a interface Backend.
"""

from __future__ import annotations

import os
import time
import webbrowser
from typing import Callable, Iterator

from .model import Layout, Monitor, Rect, WindowEntry, WindowInfo
from .platforms.base import Backend

Log = Callable[[str], None]

IGNORED_APPS = {"claude"}


def _norm(path: str) -> str:
    return os.path.normcase(os.path.normpath(path)) if path else ""


def _app_name(exe: str) -> str:
    name = exe.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1].lower()
    return name.removesuffix(".exe").removesuffix(".app")


def ignored(exe: str) -> bool:
    """Apps que ficam fora dos layouts: não são salvos, movidos nem abertos."""
    return _app_name(exe) in IGNORED_APPS


def monitor_for(rect: Rect, monitors: list[Monitor]) -> Monitor:
    """Monitor que contém o centro da janela (ou o principal, se nenhum contiver)."""
    cx, cy = rect.center()
    for m in monitors:
        if m.rect.contains(cx, cy):
            return m
    return next((m for m in monitors if m.primary), monitors[0])


def capture(backend: Backend, name: str) -> Layout:
    monitors = backend.monitors()
    entries: list[WindowEntry] = []
    for w in backend.windows():
        if ignored(w.exe):
            continue
        m = monitor_for(w.rect, monitors)
        tabs, popup = _read_tabs(backend, w)
        wa = m.work_area
        entries.append(WindowEntry(
            exe=w.exe,
            title=w.title,
            monitor_id=m.id,
            x=(w.rect.left - wa.left) / wa.width,
            y=(w.rect.top - wa.top) / wa.height,
            w=w.rect.width / wa.width,
            h=w.rect.height / wa.height,
            state=w.state,
            tabs=tabs,
            popup=popup,
            pinned=w.pinned if backend.can_pin else None,
        ))
    return Layout(name, monitors, entries)


def _read_tabs(backend: Backend, window: WindowInfo) -> tuple[list[str], bool]:
    try:
        return backend.browser_tabs(window)
    except Exception:  # noqa: BLE001 - sem as abas, a janela ainda é salva
        return [], False


def match_monitors(saved: list[Monitor], current: list[Monitor]) -> dict[str, Monitor]:
    """Para cada monitor salvo, escolhe o monitor atual mais parecido.

    Se o monitor não existir mais, as janelas vão para o monitor principal.
    """
    primary = next((m for m in current if m.primary), current[0])
    result: dict[str, Monitor] = {}
    taken: set[str] = set()

    def score(s: Monitor, c: Monitor) -> int:
        pts = 0
        if s.id == c.id:
            pts += 4
        if (s.rect.width, s.rect.height) == (c.rect.width, c.rect.height):
            pts += 2
        if (s.rect.left, s.rect.top) == (c.rect.left, c.rect.top):
            pts += 2
        if s.primary and c.primary:
            pts += 1
        return pts

    pairs = sorted(
        ((score(s, c), s.id, c) for s in saved for c in current),
        key=lambda t: -t[0],
    )
    for pts, sid, c in pairs:
        if pts < 2 or sid in result or c.id in taken:
            continue
        result[sid] = c
        taken.add(c.id)
    for s in saved:
        result.setdefault(s.id, primary)
    return result


def target_rect(entry: WindowEntry, mon: Monitor) -> Rect:
    wa = mon.work_area
    left = wa.left + round(entry.x * wa.width)
    top = wa.top + round(entry.y * wa.height)
    return Rect(left, top, left + round(entry.w * wa.width), top + round(entry.h * wa.height))


def _match(entries: list[WindowEntry], pool: list[WindowInfo],
           previous: dict[int, int]) -> list[tuple[WindowEntry, WindowInfo]]:
    """Escolhe uma janela aberta para cada entrada, entre as do mesmo app.

    Os títulos iguais são resolvidos antes, para uma entrada não ficar com a janela de outra.
    Depois vale a janela que a entrada já tinha recebido (previous: id da entrada -> janela).
    """
    pairs = [((w.title == e.title, previous.get(id(e)) == w.handle), e, w)
             for e in entries for w in pool if _norm(w.exe) == _norm(e.exe)]
    pairs.sort(key=lambda p: p[0], reverse=True)  # estável: empates seguem a ordem das listas
    result: list[tuple[WindowEntry, WindowInfo]] = []
    done: set[int] = set()
    taken: set[int] = set()
    for _score, entry, win in pairs:
        if id(entry) not in done and win.handle not in taken:
            done.add(id(entry))
            taken.add(win.handle)
            result.append((entry, win))
    return result


def _url_key(url: str) -> str:
    return url.split("://", 1)[-1].removeprefix("www.").rstrip("/")


def _shared_tabs(saved: list[str], current: list[str]) -> float:
    """Que parte das abas salvas já está aberta na janela (0.0 a 1.0)."""
    want = {_url_key(u) for u in saved}
    return len(want & {_url_key(u) for u in current}) / len(want)


def normalize_url(text: str) -> str | None:
    """Aceita 'jira.empresa.com' ou 'https://...'. Devolve None para linhas vazias/comentários."""
    url = text.strip()
    if not url or url.startswith("#"):
        return None
    if "://" not in url and not url.startswith(("mailto:", "file:")):
        url = "https://" + url
    return url


def parse_urls(text: str) -> list[str]:
    """Um link por linha (ou separados por espaço)."""
    urls: list[str] = []
    for line in text.splitlines():
        if line.strip().startswith("#"):
            continue
        urls.extend(u for u in (normalize_url(part) for part in line.split()) if u)
    return urls


def _browser_windows(backend: Backend, entries: list[WindowEntry], launch: bool, timeout: float,
                     log: Log) -> Iterator[tuple[WindowEntry, int, bool]]:
    """Acha ou abre a janela de cada entrada com abas. Devolve (entrada, janela, recém-aberta)."""
    known: dict[int, tuple[list[str], bool]] = {}  # abas de cada janela que já estava aberta, e se é popup
    taken: set[int] = set()

    def best(entry: WindowEntry, windows: list[WindowInfo]) -> tuple[float, WindowInfo | None]:
        top: tuple[float, WindowInfo | None] = (0.0, None)
        for w in windows:
            if w.handle in taken or _norm(w.exe) != _norm(entry.exe):
                continue
            if w.handle not in known:
                known[w.handle] = _read_tabs(backend, w)
            tabs, popup = known[w.handle]
            # Sem suporte a popup, o navegador reabre como janela comum, com essa aba só.
            if popup != entry.popup and not (entry.popup and len(tabs) == 1):
                continue
            score = _shared_tabs(entry.tabs, tabs)
            if score > top[0]:
                top = (score, w)
        return top

    def reuse(waiting: list[WindowEntry]) -> Iterator[tuple[WindowEntry, int, bool]]:
        """Aproveita as janelas abertas, da mais parecida para a menos, e abre as abas que faltam."""
        while waiting:
            windows = backend.windows()
            (score, win), i = max(((best(e, windows), i) for i, e in enumerate(waiting)),
                                  key=lambda s: (s[0][0], -s[1]))
            if win is None or score < 0.5:
                return
            entry = waiting.pop(i)
            taken.add(win.handle)
            have = {_url_key(u) for u in known[win.handle][0]}
            missing = [u for u in entry.tabs if _url_key(u) not in have]
            if missing and launch:
                try:
                    backend.add_tabs(win.handle, entry.exe, missing)
                except Exception as e:  # noqa: BLE001
                    log(f"  não consegui abrir {len(missing)} aba(s): {e}")
            yield entry, win.handle, False

    def same_exe(exe: str) -> list[WindowInfo]:
        return [w for w in backend.windows() if _norm(w.exe) == _norm(exe)]

    # Reaproveitar primeiro evita duplicar janelas quando o layout é aplicado duas vezes.
    waiting = list(entries)
    yield from reuse(waiting)
    if not launch:
        return

    # Navegador fechado: abre sem nenhum link antes, porque ele pode restaurar sozinho as janelas da
    # última vez. Mandar os links junto misturaria tudo e deixaria abas repetidas.
    blank: list[WindowInfo] = []
    for exe in {_norm(e.exe): e.exe for e in waiting}.values():
        if same_exe(exe):
            continue
        try:
            backend.launch(exe)
        except OSError:
            continue  # o erro aparece logo abaixo, ao abrir os links
        blank += [w for w in _wait_new_windows(backend, exe, set(), timeout) if _is_blank(backend, w)]
        known.update({w.handle: ([], False) for w in blank})
    yield from reuse(waiting)

    opened: set[str] = set()
    for entry in waiting:
        before = {w.handle for w in same_exe(entry.exe)}
        try:
            backend.open_browser(entry.exe, entry.tabs, entry.popup)
        except Exception as e:  # noqa: BLE001
            log(f"  não consegui abrir {entry.exe}: {e}")
            continue
        log(f"  abrindo: {entry.exe}")
        new = _wait_new_windows(backend, entry.exe, before, timeout)
        if new:
            opened.add(_norm(entry.exe))
            yield entry, new[0].handle, True
    # A janela vazia que o navegador mostrou ao iniciar não serve mais, a não ser que já esteja em uso.
    for w in blank:
        if _norm(w.exe) in opened and _is_blank(backend, w):
            backend.close_window(w.handle)


def _is_blank(backend: Backend, window: WindowInfo) -> bool:
    try:
        return backend.is_blank_browser(window)
    except Exception:  # noqa: BLE001 - na dúvida, a janela fica
        return False


def _wait_new_windows(backend: Backend, exe: str, before: set[int], timeout: float) -> list[WindowInfo]:
    """Espera as janelas novas do navegador aparecerem e pararem de chegar."""
    deadline = time.monotonic() + timeout
    new: list[WindowInfo] = []
    settle = 1.0 if before else 2.0  # abrindo do zero, ele pode restaurar outras janelas
    changed = time.monotonic()
    while time.monotonic() < deadline:
        time.sleep(0.5)
        now = [w for w in backend.windows() if w.handle not in before and _norm(w.exe) == _norm(exe)]
        if {w.handle for w in now} != {w.handle for w in new}:
            changed = time.monotonic()
        new = now
        if new and time.monotonic() - changed >= settle:
            break
    return new


def apply(backend: Backend, layout: Layout, *, launch_missing: bool = True,
          timeout: float = 20.0, log: Log = print,
          open_url: Callable[[str], object] = webbrowser.open_new_tab, url_wait: float = 4.0) -> None:
    mon_map = match_monitors(layout.monitors, backend.monitors())
    pending = [e for e in layout.windows if not ignored(e.exe)]
    used: set[int] = set()
    assigned: dict[int, int] = {}  # id da entrada -> janela que ela recebeu

    def restore_pin(entry: WindowEntry, handle: int, current: bool | None = None) -> None:
        """Fixa ou solta a janela. Vem antes de mover, porque fixar pode restaurar uma minimizada."""
        if not backend.can_pin or entry.pinned is None or entry.pinned == current:
            return
        try:
            backend.set_pinned(handle, entry.pinned)
        except Exception as e:  # noqa: BLE001 - a janela ainda pode ser movida
            log(f"  não consegui {'fixar' if entry.pinned else 'soltar'}: {entry.title[:50]}: {e}")

    def place_available() -> None:
        pool = [w for w in backend.windows() if w.handle not in used]
        for entry, win in _match(pending, pool, assigned):
            restore_pin(entry, win.handle, win.pinned)
            rect = target_rect(entry, mon_map[entry.monitor_id])
            try:
                backend.place(win.handle, rect, entry.state)
                log(f"  posicionada: {os.path.basename(entry.exe)} - {entry.title[:50]}")
            except Exception as e:  # noqa: BLE001
                log(f"  falhou ao mover {entry.title[:50]}: {e}")
            used.add(win.handle)
            assigned[id(entry)] = win.handle
            pending.remove(entry)

    # Janelas de navegador com abas salvas vêm primeiro: cada uma precisa da janela certa.
    restored_urls: set[str] = set()
    if backend.can_read_tabs:
        with_tabs = [e for e in pending if e.tabs]
        for entry, handle, fresh in _browser_windows(backend, with_tabs, launch_missing, timeout, log):
            pending.remove(entry)
            restored_urls.update(_url_key(u) for u in entry.tabs)
            used.add(handle)
            restore_pin(entry, handle)
            rect = target_rect(entry, mon_map[entry.monitor_id])
            try:
                backend.place(handle, rect, entry.state)
                if fresh:  # o navegador pode redimensionar a janela sozinho logo ao abrir
                    time.sleep(1.0)
                    backend.place(handle, rect, entry.state)
                log(f"  posicionada: {os.path.basename(entry.exe)} com {len(entry.tabs)} aba(s)")
            except Exception as e:  # noqa: BLE001
                log(f"  falhou ao mover {entry.title[:50]}: {e}")
        if launch_missing:
            for entry in [e for e in pending if e in with_tabs]:
                pending.remove(entry)
                log(f"  não encontrada: {os.path.basename(entry.exe)} - {entry.title[:50]}")

    place_available()

    # Links: abrem no navegador padrão. Se o navegador estava fechado, a janela que ele abrir
    # é reaproveitada para a posição salva (em vez de abrir o navegador duas vezes).
    urls = [u for u in layout.urls if _url_key(u) not in restored_urls]
    if urls:
        for url in urls:
            try:
                open_url(url)
                log(f"  link: {url}")
            except Exception as e:  # noqa: BLE001
                log(f"  não consegui abrir {url}: {e}")
        deadline = time.monotonic() + url_wait
        while pending and time.monotonic() < deadline:
            time.sleep(0.5)
            place_available()

    if not pending or not launch_missing:
        return

    # Abre uma instância para cada janela que falta (ex.: duas janelas do Chrome -> abre duas vezes).
    launched: set[str] = set()
    unplaced = list(pending)
    for entry in pending:
        key = _norm(entry.exe)
        if not entry.launch:
            continue
        try:
            backend.launch(entry.exe)
            launched.add(key)
            log(f"  abrindo: {entry.exe}")
        except OSError as e:
            log(f"  não consegui abrir {entry.exe}: {e}")
        time.sleep(0.3)

    deadline = time.monotonic() + timeout
    while pending and time.monotonic() < deadline:
        time.sleep(0.5)
        place_available()
    missing = list(pending)
    # Segunda passada: alguns apps redimensionam a janela sozinhos logo ao abrir.
    if launched:
        time.sleep(1.0)
        pending[:] = [e for e in unplaced if _norm(e.exe) in launched and e not in missing]
        # Só as janelas recém-abertas voltam para a escolha; as outras já estão no lugar.
        used.difference_update(assigned[id(e)] for e in pending if id(e) in assigned)
        quiet_log, log = log, (lambda _msg: None)
        place_available()
        log = quiet_log
    for entry in missing:
        log(f"  não encontrada: {os.path.basename(entry.exe)} - {entry.title[:50]}")
