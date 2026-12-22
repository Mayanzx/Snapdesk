"""Ícone na bandeja do sistema (perto do relógio) com o menu de layouts."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

import pystray

from . import __version__, core, updater
from .icon import make_icon
from .model import WindowInfo
from .platforms import get_backend
from .storage import LayoutStore

APP_NAME = "Snapdesk"
LAUNCHER = Path(__file__).resolve().parent.parent / "Snapdesk.pyw"
FROZEN = getattr(sys, "frozen", False)  # True quando roda como .exe/.app instalado


def _osascript(script: str) -> str | None:
    r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"')


def ask_name(title: str, prompt: str) -> str | None:
    """Caixinha para digitar o nome do layout."""
    if sys.platform == "darwin":
        # No Mac a interface só pode rodar na thread principal, então usamos o diálogo do sistema.
        name = _osascript(f'text returned of (display dialog "{_esc(prompt)}" default answer "" '
                          f'with title "{_esc(title)}")')
    else:
        import tkinter as tk
        from tkinter import simpledialog

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        try:
            name = simpledialog.askstring(title, prompt, parent=root)
        finally:
            root.destroy()
    return name.strip() if name and name.strip() else None


LINKS_HELP = ("Links que abrem no navegador junto com o layout '{name}'.\n"
              "Um por linha. Ex.: mail.google.com")


def ask_links(name: str, current: list[str]) -> list[str] | None:
    """Edita a lista de links do layout. Devolve None se a pessoa cancelar."""
    if sys.platform == "darwin":
        # O diálogo do Mac tem uma linha só: links separados por espaço.
        text = _osascript(
            f'text returned of (display dialog "{_esc(LINKS_HELP.format(name=name))} (separe por espaço)" '
            f'default answer "{_esc(" ".join(current))}" with title "{APP_NAME}")')
        return None if text is None else core.parse_urls(text)

    import tkinter as tk

    result: dict[str, list[str] | None] = {"urls": None}
    root = tk.Tk()
    root.title(f"{APP_NAME}: links de '{name}'")
    root.attributes("-topmost", True)
    root.resizable(True, True)
    tk.Label(root, text=LINKS_HELP.format(name=name), justify="left").pack(padx=12, pady=(12, 6), anchor="w")
    box = tk.Text(root, width=60, height=10, undo=True)
    box.pack(padx=12, fill="both", expand=True)
    box.insert("1.0", "\n".join(current))
    box.focus_set()

    def ok() -> None:
        result["urls"] = core.parse_urls(box.get("1.0", "end"))
        root.destroy()

    buttons = tk.Frame(root)
    buttons.pack(padx=12, pady=12, anchor="e")
    tk.Button(buttons, text="Cancelar", width=10, command=root.destroy).pack(side="right", padx=(6, 0))
    tk.Button(buttons, text="Salvar", width=10, command=ok, default="active").pack(side="right")
    root.bind("<Escape>", lambda _e: root.destroy())
    root.mainloop()
    return result["urls"]


def confirm(title: str, msg: str) -> bool:
    if sys.platform == "darwin":
        return _osascript(f'button returned of (display dialog "{_esc(msg)}" with title "{_esc(title)}" '
                          f'buttons {{"Não", "Sim"}} default button "Sim")') == "Sim"
    import tkinter as tk
    from tkinter import messagebox

    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        return messagebox.askyesno(title, msg, parent=root)
    finally:
        root.destroy()


# --- Iniciar com o sistema -------------------------------------------------

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
MAC_PLIST = Path.home() / "Library" / "LaunchAgents" / "com.snapdesk.app.plist"
LINUX_DESKTOP = Path.home() / ".config" / "autostart" / "snapdesk.desktop"


def _launch_args() -> list[str]:
    """Comando para abrir o Snapdesk no login."""
    if FROZEN:
        return [sys.executable]
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    return [str(pythonw if pythonw.exists() else exe), str(LAUNCHER)]


def startup_enabled() -> bool:
    if sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
                winreg.QueryValueEx(k, APP_NAME)
                return True
        except OSError:
            return False
    if sys.platform == "darwin":
        return MAC_PLIST.exists()
    return LINUX_DESKTOP.exists()


def set_startup(enabled: bool) -> None:
    if sys.platform == "win32":
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if enabled:
                winreg.SetValueEx(k, APP_NAME, 0, winreg.REG_SZ, " ".join(f'"{a}"' for a in _launch_args()))
            else:
                try:
                    winreg.DeleteValue(k, APP_NAME)
                except OSError:
                    pass
        return
    target = MAC_PLIST if sys.platform == "darwin" else LINUX_DESKTOP
    if not enabled:
        target.unlink(missing_ok=True)
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    plist_args = "".join("<string>%s</string>" % a for a in _launch_args())
    cmdline = " ".join('"%s"' % a for a in _launch_args())
    if sys.platform == "darwin":
        target.write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.snapdesk.app</string>
  <key>ProgramArguments</key><array>{plist_args}</array>
  <key>RunAtLoad</key><true/>
</dict></plist>
""", encoding="utf-8")
    else:
        target.write_text(f"""[Desktop Entry]
Type=Application
Name={APP_NAME}
Exec={cmdline}
X-GNOME-Autostart-enabled=true
""", encoding="utf-8")


# --- App da bandeja ---------------------------------------------------------

class TrayIcon(pystray.Icon):
    def _on_notify(self, wparam, lparam):
        # No Windows, o pystray só remonta o menu depois de um clique num item. Remontamos ao abrir
        # para a lista de janelas estar sempre em dia.
        if lparam == 0x0205:  # WM_RBUTTONUP
            self.update_menu()
        return super()._on_notify(wparam, lparam)


def window_label(title: str) -> str:
    label = title if len(title) <= 60 else title[:59] + "…"
    # No menu do Windows, um "&" sozinho some e sublinha a letra seguinte.
    return label.replace("&", "&&") if sys.platform == "win32" else label


class TrayApp:
    def __init__(self) -> None:
        self.store = LayoutStore()
        self.backend = get_backend()
        self.busy = threading.Lock()
        self.updates = updater.UpdateState()
        self._update_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._running = 0  # ações do usuário em andamento (inclui janelinhas abertas)
        self._closing = False
        self.icon = TrayIcon("snapdesk", make_icon(), APP_NAME, menu=pystray.Menu(self._menu_items))

    def notify(self, msg: str) -> None:
        try:
            self.icon.notify(msg, APP_NAME)
        except Exception:  # noqa: BLE001 - notificação é opcional
            pass

    def _bg(self, fn, *args) -> None:
        with self._state_lock:
            if self._closing:  # o app já vai reabrir na versão nova
                return
            self._running += 1

        def run():
            try:
                fn(*args)
            finally:
                with self._state_lock:
                    self._running -= 1

        threading.Thread(target=run, daemon=True).start()

    def _action(self, fn, *args):
        # pystray conta os argumentos da função, então criamos uma sem argumentos.
        def run():
            self._bg(fn, *args)
        return run

    # Ações
    def apply_layout(self, name: str) -> None:
        if not self.busy.acquire(blocking=False):
            self.notify("Já estou aplicando um layout, aguarde.")
            return
        try:
            layout = self.store.get(name)
            if not layout:
                self.notify(f"Layout '{name}' não encontrado.")
                return
            messages: list[str] = []
            core.apply(self.backend, layout, log=messages.append)
            missing = sum("não encontrada" in m for m in messages)
            unpinned = sum("não consegui fixar" in m for m in messages)
            self.notify(f"'{name}' aplicado." + (f" {missing} janela(s) não encontrada(s)." if missing else "")
                        + (f" Não consegui fixar {unpinned} janela(s) por cima." if unpinned else ""))
        finally:
            self.busy.release()

    def save_current(self) -> None:
        name = ask_name("Salvar layout", "Nome do layout (ex.: Trabalho, Jogos):")
        if not name:
            return
        if name in self.store.names() and not confirm("Salvar layout", f"Já existe '{name}'. Substituir?"):
            return
        if self.backend.can_read_tabs:
            self.notify("Salvando... As abas do navegador vão passar rapidinho na tela.")
        layout = core.capture(self.backend, name)
        old = self.store.get(name)
        if old:
            layout.urls = old.urls  # mantém os links ao salvar por cima
        self.store.save(layout)
        self.icon.update_menu()
        tabs = sum(len(w.tabs) for w in layout.windows)
        pinned = sum(bool(w.pinned) for w in layout.windows)
        self.notify(f"'{name}' salvo com {len(layout.windows)} janelas" + (f" e {tabs} aba(s)." if tabs else ".")
                    + (f" {pinned} fixada(s) por cima." if pinned else ""))

    def edit_links(self, name: str) -> None:
        layout = self.store.get(name)
        if not layout:
            return
        urls = ask_links(name, layout.urls)
        if urls is None:
            return
        layout.urls = urls
        self.store.save(layout)
        self.notify(f"'{name}': {len(urls)} link(s) salvos." if urls else f"'{name}': sem links.")

    def delete_layout(self, name: str) -> None:
        if confirm("Excluir layout", f"Excluir o layout '{name}'?"):
            self.store.delete(name)
            self.icon.update_menu()

    def toggle_pin(self, window: WindowInfo) -> None:
        pinned = not window.pinned
        try:
            self.backend.set_pinned(window.handle, pinned)
        except Exception:  # noqa: BLE001 - janela já fechada ou app rodando como administrador
            self.notify(f"Não consegui {'fixar' if pinned else 'soltar'} '{window.title[:60]}'. "
                        "A janela pode ter sido fechada ou o app pode estar aberto como administrador.")
            return
        self.icon.update_menu()
        self.notify(f"'{window.title[:60]}' " + ("fixada por cima." if pinned else "não está mais fixada."))

    def open_folder(self) -> None:
        folder = self.store.path.parent
        folder.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(folder)  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(folder)])

    def toggle_startup(self) -> None:
        set_startup(not startup_enabled())
        self.icon.update_menu()

    # Atualizações
    def _update_loop(self) -> None:
        updater.clean_downloads()
        result = self.updates.take_result()
        if result:
            version, ok = result
            self.notify(f"Snapdesk atualizado para a versão {version}." if ok else
                        f"Não consegui instalar a versão {version}. Vou tentar de novo amanhã.")
        while True:
            wait = updater.CHECK_EVERY
            if self.updates.auto:
                try:
                    self.update_now(manual=False)
                except Exception:  # noqa: BLE001 - sem internet, por exemplo
                    wait = updater.RETRY_CHECK
            time.sleep(wait)

    def check_updates(self) -> None:
        try:
            self.update_now(manual=True)
        except Exception as e:  # noqa: BLE001
            self.notify(f"Atualização: {e}")

    def update_now(self, manual: bool) -> None:
        if not self._update_lock.acquire(blocking=False):
            if manual:
                self.notify("Já estou procurando atualizações.")
            return
        try:
            update = updater.check()
            if not update:
                if manual:
                    self.notify(f"Você já tem a versão mais recente ({__version__}).")
                return
            if not updater.can_install():
                if manual:
                    webbrowser.open(updater.RELEASES_PAGE)
                elif self.updates.first_notice(update.version):
                    self.notify(f"A versão {update.version} está disponível. "
                                "Clique em \"Procurar atualizações\" no menu para baixar.")
                return
            if not manual and not self.updates.should_try(update.version):
                return
            if manual:
                self.notify(f"Baixando a versão {update.version}...")
            installer = updater.download(update)
            # A verificação manual conta como uma ação em andamento (ela mesma).
            self._close_when_idle(1 if manual else 0)
            try:
                self.updates.record_attempt(update.version)
                release_instance_lock()  # o instalador não roda enquanto o app parecer aberto
                updater.start_installer(installer)
            except Exception:
                already_running()  # retoma a trava, já que o app continua aberto
                self._closing = False
                raise
            self.icon.stop()
        finally:
            self._update_lock.release()

    def _close_when_idle(self, own_actions: int) -> None:
        """Espera o usuário terminar o que está fazendo antes de fechar o app."""
        while True:
            with self._state_lock:
                if self._running <= own_actions:
                    self._closing = True
                    return
            time.sleep(1)

    def toggle_auto_update(self) -> None:
        self.updates.auto = not self.updates.auto
        self.icon.update_menu()

    def _pin_items(self):
        try:
            windows = self.backend.windows()
        except Exception:  # noqa: BLE001 - o resto do menu precisa continuar funcionando
            windows = []
        for w in sorted(windows, key=lambda w: (not w.pinned, w.title.lower())):
            yield pystray.MenuItem(window_label(w.title), self._action(self.toggle_pin, w),
                                   checked=lambda _it, pinned=w.pinned: pinned)
        if not windows:
            yield pystray.MenuItem("Nenhuma janela aberta", None, enabled=False)
        if sys.platform != "win32":  # no Linux o menu só é remontado depois de um clique num item
            yield pystray.Menu.SEPARATOR
            yield pystray.MenuItem("Atualizar lista", lambda: None)

    # Menu (no Windows, montado de novo toda vez que é aberto)
    def _menu_items(self):
        names = self.store.names()
        if names:
            for n in names:
                yield pystray.MenuItem(n, self._action(self.apply_layout, n))
        else:
            yield pystray.MenuItem("Nenhum layout salvo", None, enabled=False)
        yield pystray.Menu.SEPARATOR
        yield pystray.MenuItem("Salvar layout atual...", lambda: self._bg(self.save_current))
        if names:
            yield pystray.MenuItem("Links do navegador", pystray.Menu(*[
                pystray.MenuItem(n, self._action(self.edit_links, n)) for n in names
            ]))
            yield pystray.MenuItem("Excluir layout", pystray.Menu(*[
                pystray.MenuItem(n, self._action(self.delete_layout, n)) for n in names
            ]))
        if self.backend.can_pin:
            yield pystray.MenuItem("Fixar janela por cima", pystray.Menu(*self._pin_items()))
        yield pystray.MenuItem("Abrir pasta dos layouts", lambda: self.open_folder())
        yield pystray.MenuItem("Iniciar com o Windows" if sys.platform == "win32" else "Iniciar com o sistema",
                               lambda: self.toggle_startup(), checked=lambda _it: startup_enabled())
        if FROZEN:  # rodando pelo código-fonte, quem atualiza é o git
            yield pystray.MenuItem("Atualizar automaticamente" if sys.platform == "win32"
                                   else "Avisar sobre versões novas",
                                   lambda: self.toggle_auto_update(), checked=lambda _it: self.updates.auto)
            yield pystray.MenuItem(f"Procurar atualizações (versão {__version__})",
                                   lambda: self._bg(self.check_updates))
        yield pystray.Menu.SEPARATOR
        yield pystray.MenuItem("Sair", lambda: self.icon.stop())

    def run(self, warning: str | None = None) -> None:
        def setup(icon):
            icon.visible = True
            if warning:
                self.notify(warning)
            if FROZEN:
                threading.Thread(target=self._update_loop, daemon=True).start()

        self.icon.run(setup=setup)


def show_error(msg: str) -> None:
    if sys.platform == "darwin":
        _osascript(f'display dialog "{_esc(msg)}" with title "{APP_NAME}" buttons {{"OK"}} with icon stop')
        return
    import tkinter as tk
    from tkinter import messagebox

    root = tk.Tk()
    root.withdraw()
    try:
        messagebox.showerror(APP_NAME, msg, parent=root)
    finally:
        root.destroy()


_instance_lock = None


def already_running() -> bool:
    """Evita dois ícones na bandeja se o app for aberto duas vezes."""
    global _instance_lock
    if sys.platform == "win32":
        import ctypes
        _instance_lock = ctypes.windll.kernel32.CreateMutexW(None, False, "SnapdeskMutex")
        return ctypes.windll.kernel32.GetLastError() == 183  # ERROR_ALREADY_EXISTS
    import fcntl
    import tempfile
    _instance_lock = open(Path(tempfile.gettempdir()) / f"snapdesk-{os.getuid()}.lock", "w")
    try:
        fcntl.flock(_instance_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return False
    except OSError:
        return True


def release_instance_lock() -> None:
    global _instance_lock
    if sys.platform == "win32" and _instance_lock:
        import ctypes
        ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(_instance_lock))
        _instance_lock = None


def main() -> None:
    if already_running():
        show_error("O Snapdesk já está aberto. Procure o ícone perto do relógio.")
        return
    try:
        app = TrayApp()
    except Exception as e:  # noqa: BLE001 - mostra o motivo em vez de fechar em silêncio
        show_error(str(e))
        return
    warning = None
    if sys.platform.startswith("linux"):
        from .platforms.linux import session_warning
        warning = session_warning()
    app.run(warning)
