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
FUN = ["https://www.wikipedia.org/", LOCAL + "?video"]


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


def dump(ws):  # TEMP
    ui = browsers._Automation()
    for w in ws:
        r = ui.root(w.handle)
        f = r.FindAll(4, ui.uia.CreateTrueCondition())
        print("DUMP", w.title, repr(r.CurrentName))
        for i in range(min(f.Length, 90)):
            e = f.GetElement(i)
            print("   ", e.CurrentControlType, e.CurrentClassName, repr((e.CurrentName or "")[:50]), e.CurrentAutomationId)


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

    def tabs(saved):
        return sorted(sorted(w.tabs) for w in saved.windows)

    kill()
    want = sorted([sorted(WORK), sorted(FUN)])
    flags = [] if name == "firefox" else ["--no-first-run", "--no-default-browser-check"]
    for urls in (WORK, FUN):
        before = {w.handle for w in windows()}
        args, rest = browsers.new_window_args(exe, urls)
        subprocess.Popen([exe, *flags, *args])
        for _ in range(60):
            time.sleep(0.5)
            if new := [w for w in windows() if w.handle not in before]:
                break
        time.sleep(4)
        if rest:
            backend.add_tabs(new[0].handle, exe, rest)
            time.sleep(4)
    places = [Rect(20, 20, 620, 620), Rect(300, 100, 1000, 700)]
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

    kill()
    log = []
    core.apply(backend, saved, log=log.append)
    time.sleep(3)
    back = layout()
    missing = [t for t in want if t not in tabs(back)]
    check("reabre o navegador com as abas", not missing, f"{tabs(back)} {log}")
    near = all(any(sorted(b.tabs) == sorted(s.tabs) and abs(b.x - s.x) + abs(b.y - s.y) + abs(b.w - s.w) < 0.03
                   for b in back.windows) for s in saved.windows)
    check("cada janela volta para o lugar", near, [(w.tabs[:1], w.x, w.y, w.w) for w in back.windows])

    kill()
    subprocess.Popen([exe, *flags, private, LOCAL + "?segredo"])
    time.sleep(10)
    secret = layout()
    dump(windows())  # TEMP
    check("janela anônima não tem as abas salvas", bool(secret.windows) and not any(
        "segredo" in t for w in secret.windows for t in w.tabs), [(w.title, w.tabs) for w in secret.windows])
    kill()
    return 1 if check.failed else 0


if __name__ == "__main__":
    sys.exit(main())
