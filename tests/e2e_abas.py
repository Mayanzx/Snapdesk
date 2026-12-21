"""Teste das abas com navegadores de verdade no Windows (só no GitHub Actions).

Uso: python tests/e2e_abas.py chrome
Fecha o navegador à força várias vezes: não rode na sua máquina.
"""

import http.server
import os
import subprocess
import sys
import threading
import time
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
        body = f"<title>{self.path}</title><h1>{self.path}</h1><div role=tab class=Tab>aba da página</div>".encode()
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


def dump_all():  # TEMP
    import ctypes
    from snapdesk.platforms import windows as W

    def cb(h, _):
        if "msedge" in W._exe_of(h):
            print("WIN", h, repr(W._title(h)), W._class_name(h), "vis", W.user32.IsWindowVisible(h), "cloak",
                  W._is_cloaked(h), "owner", W.user32.GetWindow(h, 4), hex(W.user32.GetWindowLongPtrW(h, -20)))
        return True
    W.user32.EnumWindows(W.WndEnumProc(cb), 0)
    print(subprocess.run(["powershell", "-c", "Get-CimInstance Win32_Process -Filter \"name='msedge.exe'\" | % CommandLine"],
                         capture_output=True, text=True).stdout[:3000])


def skip_first_run(name, exe):
    """Tira da frente as telas de boas-vindas, que só aparecem num navegador recém-instalado."""
    if name == "firefox":
        policies = Path(exe).parent / "distribution" / "policies.json"
        policies.parent.mkdir(exist_ok=True)
        policies.write_text('{"policies": {"SkipTermsOfUse": true, "OverrideFirstRunPage": "", '
                            '"DontCheckDefaultBrowser": true, "DisableTelemetry": true}}')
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
        # O Opera recém-instalado abre uma página de boas-vindas dele junto.
        return sorted(sorted(clean(t) for t in w.tabs if "opera.com" not in t) for w in saved.windows)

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

    titles = sorted(w.title for w in windows())
    start = time.monotonic()
    saved = layout()
    check("salva as abas de cada janela", tabs(saved) == want, f"{tabs(saved)} em {time.monotonic() - start:.1f}s")
    time.sleep(0.5)
    check("volta para a aba que estava aberta", sorted(w.title for w in windows()) == titles)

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

    def reopen(how, strict):
        log = []
        core.apply(backend, saved, log=log.append)
        time.sleep(3)
        back = layout()
        if not back.windows:
            dump_all()
        found = tabs(back) == want if strict else all(
            any(set(t) <= set(b) for b in tabs(back)) for t in want)
        check(f"reabre com as abas depois de {how}", found, f"{tabs(back)} {log}")
        near = all(any(set(map(clean, s.tabs)) <= set(map(clean, b.tabs)) and abs(b.x - s.x) + abs(b.y - s.y) + abs(b.w - s.w) < 0.03
                       for b in back.windows) for s in saved.windows)
        check("cada janela volta para o lugar", near, [(w.tabs[:1], w.x, w.y, w.w) for w in back.windows])

    for w in windows():
        backend.close_window(w.handle)
    time.sleep(4)
    check("navegador fechou", not windows())
    reopen("fechar", strict=True)
    kill()
    # Depois de uma queda, alguns navegadores juntam as abas recuperadas na janela recém-aberta.
    reopen("uma queda", strict=False)

    kill()
    subprocess.Popen([exe, *flags, private, LOCAL + "?segredo"])
    time.sleep(10)
    secret = layout()
    check("janela anônima não tem as abas salvas", bool(secret.windows) and not any(
        "segredo" in t for w in secret.windows for t in w.tabs), [(w.title, w.tabs) for w in secret.windows])
    kill()
    return 1 if check.failed else 0


if __name__ == "__main__":
    sys.exit(main())
