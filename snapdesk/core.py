"""Lógica principal: capturar o layout atual e aplicar um layout salvo.

Não depende de sistema operacional: usa apenas a interface Backend.
"""

from __future__ import annotations

import os
import time
import webbrowser
from typing import Callable

from .model import Layout, Monitor, Rect, WindowEntry, WindowInfo
from .platforms.base import Backend

Log = Callable[[str], None]


def _norm(path: str) -> str:
    return os.path.normcase(os.path.normpath(path)) if path else ""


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
        m = monitor_for(w.rect, monitors)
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
        ))
    return Layout(name, monitors, entries)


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


def _pick(entry: WindowEntry, pool: list[WindowInfo]) -> WindowInfo | None:
    same_exe = [w for w in pool if _norm(w.exe) == _norm(entry.exe)]
    if not same_exe:
        return None
    for w in same_exe:
        if w.title == entry.title:
            return w
    return same_exe[0]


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


def apply(backend: Backend, layout: Layout, *, launch_missing: bool = True,
          timeout: float = 20.0, log: Log = print,
          open_url: Callable[[str], object] = webbrowser.open_new_tab, url_wait: float = 4.0) -> None:
    mon_map = match_monitors(layout.monitors, backend.monitors())
    pending = list(layout.windows)
    used: set[int] = set()

    def place_available() -> None:
        pool = [w for w in backend.windows() if w.handle not in used]
        for entry in list(pending):
            win = _pick(entry, pool)
            if not win:
                continue
            rect = target_rect(entry, mon_map[entry.monitor_id])
            try:
                backend.place(win.handle, rect, entry.state)
                log(f"  posicionada: {os.path.basename(entry.exe)} - {entry.title[:50]}")
            except Exception as e:  # noqa: BLE001
                log(f"  falhou ao mover {entry.title[:50]}: {e}")
            used.add(win.handle)
            pool.remove(win)
            pending.remove(entry)

    place_available()

    # Links: abrem no navegador padrão. Se o navegador estava fechado, a janela que ele abrir
    # é reaproveitada para a posição salva (em vez de abrir o navegador duas vezes).
    if layout.urls:
        for url in layout.urls:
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
        used.clear()
        pending[:] = [e for e in layout.windows if _norm(e.exe) in launched and e not in missing]
        quiet_log, log = log, (lambda _msg: None)
        place_available()
        log = quiet_log
    for entry in missing:
        log(f"  não encontrada: {os.path.basename(entry.exe)} - {entry.title[:50]}")
