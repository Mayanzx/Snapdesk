"""Teste das abas com navegadores de verdade no Windows (só no GitHub Actions).

Uso: python tests/e2e_abas.py chrome
Fecha o navegador à força várias vezes: não rode na sua máquina.
"""

import ctypes
import http.server
import os
import re
import subprocess
import sys
import threading
import time
import winreg
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from snapdesk import core  # noqa: E402
from snapdesk.model import Rect  # noqa: E402
from snapdesk.platforms import browsers, get_backend  # noqa: E402

PATHS = {
    "chrome": (r"Google\Chrome\Application\chrome.exe", "--incognito"),
    "edge": (r"Microsoft\Edge\Application\msedge.exe", "--inprivate"),
    "brave": (r"BraveSoftware\Brave-Browser\Application\brave.exe", "--incognito"),
    "opera": (r"Opera\opera.exe", "--private"),
    "firefox": (r"Mozilla Firefox\firefox.exe", "-private-window"),
}
LOCAL = "http://127.0.0.1:8766/"
WORK = [LOCAL + "?email", "https://example.com/?a=1", LOCAL + "?tarefas"]
FUN = ["https://www.wikipedia.org", LOCAL + "?video"]


class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = f"<title>{self.path}</title><h1>{self.path}</h1><div role=tab class=Tab>aba da página</div>"
        if "abre" in self.path:
            body += ("<button onclick=\"window.open('/?popout=feed', 'f', 'popup,width=500,height=600')\">"
                     "abrir popup</button>")
        body = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


def check(what, ok, detail=""):
    print(("ok      " if ok else "FALHOU  ") + what, detail, flush=True)
    if not ok:
        check.failed = True


check.failed = False


def skip_first_run(name, exe):
    """Tira da frente as telas de boas-vindas, que só aparecem num navegador recém-instalado."""
    if name == "firefox":
        policies = Path(exe).parent / "distribution" / "policies.json"
        policies.parent.mkdir(exist_ok=True)
        policies.write_text('{"policies": {"SkipTermsOfUse": true, "OverrideFirstRunPage": "", '
                            '"DontCheckDefaultBrowser": true, "DisableTelemetry": true}}')
    if name == "edge":
        with winreg.CreateKey(winreg.HKEY_LOCAL_MACHINE, r"Software\Policies\Microsoft\Edge") as key:
            winreg.SetValueEx(key, "HideFirstRunExperience", 0, winreg.REG_DWORD, 1)
    if name == "chrome":
        first_run = Path(os.environ["LOCALAPPDATA"], "Google", "Chrome", "User Data", "First Run")
        first_run.parent.mkdir(parents=True, exist_ok=True)
        first_run.touch()


def main() -> int:
    name = sys.argv[1]
    rel, private = PATHS[name]
    bases = [os.environ["ProgramFiles"], os.environ["ProgramFiles(x86)"], os.environ["LOCALAPPDATA"]]
    exe = next(os.path.join(b, rel) for b in bases if os.path.exists(os.path.join(b, rel)))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 8766), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    backend = get_backend()

    def windows():
        return [w for w in backend.windows() if os.path.normcase(w.exe) == os.path.normcase(exe)]

    def layout():
        saved = core.capture(backend, "e2e")
        saved.windows = [w for w in saved.windows if os.path.normcase(w.exe) == os.path.normcase(exe)]
        return saved

    def kill():
        subprocess.run(["taskkill", "/F", "/IM", os.path.basename(exe)], capture_output=True)
        time.sleep(3)

    def clean(url):  # a barra no fim pode faltar se a página ainda estava carregando
        return url.rstrip("/")

    def tabs(saved):
        # Navegador recém-instalado ou atualizado abre páginas dele ("Novidades"), que não contam.
        return sorted(sorted(clean(t) for t in w.tabs if not re.search(r"opera\.com|microsoft\.com", t))
                      for w in saved.windows)

    kill()
    skip_first_run(name, exe)
    want = sorted([sorted(WORK), sorted(FUN)])
    flags = [] if name == "firefox" else ["--no-first-run", "--no-default-browser-check"]
    for urls in (WORK, FUN):
        before = {w.handle for w in windows()}
        subprocess.Popen([exe, *flags, *browsers.new_window_args(exe, urls)])
        for _ in range(60):
            time.sleep(0.5)
            if any(w.handle not in before for w in windows()):
                break
        time.sleep(4)
    places = [Rect(20, 20, 820, 620), Rect(200, 100, 1000, 700)]
    for w, r in zip(windows(), places):
        backend.place(w.handle, r, "normal")
    time.sleep(1)

    for _ in range(40):  # espera as duas páginas da frente carregarem
        titles = sorted(w.title for w in windows())
        if titles[0].startswith("/?email") and titles[1].startswith("Wikipedia"):
            break
        time.sleep(0.5)
    start = time.monotonic()
    saved = layout()
    check("salva as abas de cada janela", tabs(saved) == want, f"{tabs(saved)} em {time.monotonic() - start:.1f}s")
    for _ in range(10):  # numa máquina ocupada, o título demora a acompanhar a troca de aba
        time.sleep(0.5)
        after = sorted(w.title for w in windows())
        if after == titles:
            break
    check("volta para a aba que estava aberta", after == titles, f"{titles} -> {after}")

    backend.place(windows()[0].handle, places[0], "minimized")
    time.sleep(1)
    again = layout()
    check("lê janela minimizada", tabs(again) == want, tabs(again))
    check("e ela continua minimizada", sum(w.state == "minimized" for w in windows()) == 1)

    log = []
    core.apply(backend, saved, log=log.append)
    check("reaplicar não duplica janelas", len(windows()) == 2, log)

    # Uma aba a menos na janela aberta: deve voltar nela, e não na outra.
    extra = LOCAL + "?nova"
    entry = next(w for w in saved.windows if FUN[1] in w.tabs)
    entry.tabs.append(extra)
    core.apply(backend, saved, log=log.append)
    time.sleep(3)
    want = sorted([sorted(WORK), sorted([*FUN, extra])])
    check("abre a aba que falta na janela certa", tabs(layout()) == want, tabs(layout()))

    def reopen(how):
        log = []
        core.apply(backend, saved, log=log.append)
        time.sleep(3)
        back = layout()
        check(f"reabre com as abas depois de {how}, sem repetir", [t for t in tabs(back) if t] == want, f"{tabs(back)} {log} {[w.title for w in back.windows]}")
        check("fecha a janela inicial vazia", not any(backend.is_blank_browser(w) for w in windows()))
        near = all(any(set(map(clean, s.tabs)) <= set(map(clean, b.tabs)) and abs(b.x - s.x) + abs(b.y - s.y) + abs(b.w - s.w) < 0.03
                       for b in back.windows) for s in saved.windows)
        check("cada janela volta para o lugar", near, [(w.tabs[:1], w.x, w.y, w.w) for w in back.windows])

    for w in windows():
        backend.close_window(w.handle)
    time.sleep(4)
    if windows():  # alguns perguntam antes de fechar várias abas
        kill()
    reopen("fechar")
    kill()
    reopen("uma queda")

    kill()
    subprocess.Popen([exe, *flags, private, LOCAL + "?segredo"])
    time.sleep(10)
    secret = layout()
    check("janela anônima não tem as abas salvas", bool(secret.windows) and not any(
        "segredo" in t for w in secret.windows for t in w.tabs), [(w.title, w.tabs) for w in secret.windows])

    # Popup: janela sem barra de abas, que o site abre com window.open.
    def find_button(ui):
        """O navegador monta a árvore de acessibilidade aos poucos, então procura por até 15 segundos."""
        names = []
        for _ in range(30):
            for w in windows():
                found = ui.root(w.handle).FindAll(4, ui.uia.CreatePropertyCondition(browsers.UIA_CONTROL_TYPE, 50000))
                buttons = [found.GetElement(i) for i in range(found.Length)]
                names = [b.CurrentName for b in buttons]
                for button in buttons:
                    if button.CurrentName == "abrir popup":
                        return w, button
            time.sleep(0.5)
        print("botão da popup não encontrado:", names, flush=True)
        return None, None

    def press_button():
        ui = browsers._Automation()
        w, button = find_button(ui)
        if button and name == "firefox":  # clique de verdade: o Firefox bloqueia popup sem ação do usuário
            browsers.focus(w.handle)
            r = button.CurrentBoundingRectangle
            user32 = ctypes.windll.user32
            user32.SetCursorPos((r.left + r.right) // 2, (r.top + r.bottom) // 2)
            user32.mouse_event(2, 0, 0, 0, 0)
            user32.mouse_event(4, 0, 0, 0, 0)
        elif button:
            ui._pattern(button, 10000, ui.api.IUIAutomationInvokePattern).Invoke()

    def close():
        for w in windows():
            backend.close_window(w.handle)
        time.sleep(4)
        kill()  # se ainda sobrou algo; fechar antes evita que o Firefox ofereça o modo de segurança

    def open_popup(*args):
        close()
        subprocess.Popen([exe, *flags, *args, LOCAL + "?abre"])
        time.sleep(8)
        layout()  # o navegador só monta a árvore de acessibilidade depois da primeira leitura
        press_button()
        time.sleep(4)
        return layout()

    def popups(saved):
        return [w for w in saved.windows if any("popout" in t for t in w.tabs)]

    secret = open_popup(private)
    check("popup anônima abre e não é salva", len(secret.windows) >= 2 and not popups(secret),
          [(w.title, w.tabs, w.popup) for w in secret.windows])

    saved = open_popup()
    found = popups(saved)
    check("salva o endereço da popup", len(found) == 1 and (found[0].popup or name == "firefox") and found[0].tabs == [LOCAL + "?popout=feed"],
          [(w.title, w.tabs, w.popup) for w in saved.windows])
    popup = next(w for w in windows() if "popout" in w.title)
    backend.set_pinned(popup.handle, True)
    # Larga o bastante para o Opera: a janela comum dele não fica com menos de uns 680 pixels.
    backend.place(popup.handle, Rect(300, 80, 1010, 680), "normal")
    time.sleep(1)
    saved = layout()
    close()
    for again in ("reabre a popup fixada e no lugar", "reaplicar não duplica a popup"):
        log = []
        core.apply(backend, saved, log=log.append)
        time.sleep(3)
        back = layout()
        now, was = popups(back), popups(saved)
        ok = len(now) == len(was) == 1 and now[0].pinned and abs(now[0].x - was[0].x) + abs(now[0].w - was[0].w) < 0.03
        # Opera e Firefox abrem uma janela comum, a não ser que restaurem a popup da sessão anterior.
        check(again, ok and (now[0].popup or name in ("opera", "firefox")),
              [(w.title, w.tabs, w.popup, w.pinned, w.x, w.w) for w in back.windows] + log)
    kill()
    return 1 if check.failed else 0


if __name__ == "__main__":
    sys.exit(main())
